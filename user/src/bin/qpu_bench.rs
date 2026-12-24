#![no_std]
#![no_main]

use user_lib::qpu::*;
use user_lib::{exit, fork, open, println, read, sleep, waitpid, yield_, OpenFlags};

const MAX_OFFERS: u32 = 1024;
const MAX_OWNERS: u32 = 8;
const TAPE_MAGIC: u32 = u32::from_le_bytes(*b"QPB1");

struct Tape(usize);

impl Tape {
    fn bytes<const N: usize>(&self) -> [u8; N] {
        let mut bytes = [0; N];
        assert_eq!(read(self.0, &mut bytes), N as isize, "truncated workload tape");
        bytes
    }

    fn word(&self) -> u32 {
        u32::from_le_bytes(self.bytes())
    }
}

struct Offer {
    planned: u32,
    owner: u32,
    estimate: u32,
    actual: u32,
    seed: u32,
}

impl Offer {
    const EMPTY: Self = Self { planned: 0, owner: 0, estimate: 0, actual: 0, seed: 0 };
}

// Only the init thread writes this buffer. Forked burst workers receive
// private address spaces and read their copy of the current session.
static mut OFFERS: [Offer; MAX_OFFERS as usize] = [const { Offer::EMPTY }; MAX_OFFERS as usize];

struct Case<'a> {
    id: u32,
    owners: u32,
    policy: u32,
    threshold: u32,
    capacity: u32,
    start: u32,
    end: u32,
    batch: bool,
    digest: [u8; 32],
    offers: &'a [Offer],
}

impl<'a> Case<'a> {
    fn read(tape: &Tape, id: u32, storage: &'a mut [Offer]) -> Self {
        let count = tape.word();
        let owners = tape.word();
        let policy = tape.word();
        let threshold = tape.word();
        let capacity = tape.word();
        let start = tape.word();
        let end = tape.word();
        let batch = tape.word() == 1;
        let digest = tape.bytes();
        assert!(count <= MAX_OFFERS && (1..=MAX_OWNERS).contains(&owners) && start < end);
        assert!(!batch || owners == 1);
        let offers = &mut storage[..count as usize];
        for offer in offers.iter_mut() {
            *offer = Offer {
                planned: tape.word(),
                owner: tape.word(),
                estimate: tape.word(),
                actual: tape.word(),
                seed: tape.word(),
            };
            assert!(offer.planned < end && (1..=owners).contains(&offer.owner));
            assert!(owners == 1 || offer.planned == 0, "multiple owners require a burst");
        }
        Self { id, owners, policy, threshold, capacity, start, end, batch, digest, offers }
    }
}

struct Pending {
    handles: [JobHandle; MAX_PER_OWNER],
    cursor: usize,
}

impl Pending {
    fn new() -> Self {
        Self { handles: [0; MAX_PER_OWNER], cursor: 0 }
    }

    fn submit(&mut self, id: u32, offer: &Offer, end: u64) -> bool {
        let desc = JobDesc {
            circuit_tag: id,
            seed: offer.seed,
            n_qubits: 8,
            depth: 4,
            shots: 16,
            estimated_ticks: offer.estimate,
            actual_ticks: offer.actual,
        };
        if self.handles.iter().all(|&handle| handle != 0) {
            self.reap_one();
        }
        if clock() >= end {
            return false;
        }
        match qpu_submit(&desc) {
            Ok(handle) => *self.handles.iter_mut().find(|slot| **slot == 0).unwrap() = handle,
            Err(EAGAIN | ENOSPC) => {}
            Err(error) => panic!("QPU submission {} failed: {}", id, error),
        }
        true
    }

    fn reap_one(&mut self) {
        for _ in 0..MAX_PER_OWNER {
            let handle = &mut self.handles[self.cursor];
            self.cursor = (self.cursor + 1) % MAX_PER_OWNER;
            if *handle == 0 {
                continue;
            }
            match qpu_get_result(*handle) {
                Ok(_) => *handle = 0,
                Err(EAGAIN) => {}
                Err(error) => panic!("QPU result {} failed: {}", handle, error),
            }
            return;
        }
    }

    fn drain(self) {
        for handle in self.handles.into_iter().filter(|handle| *handle != 0) {
            qpu_wait(handle).unwrap();
            qpu_get_result(handle).unwrap();
        }
    }
}

fn clock() -> u64 {
    let time: u64;
    unsafe { core::arch::asm!("rdtime {}", out(reg) time, options(nomem, nostack)) };
    time
}

fn await_time(target: u64, pending: &mut Pending, scale: u64) {
    let mut now = clock();
    let mut reap_at = now;
    while now < target {
        let slack_us = (target - now) / scale;
        if slack_us > 100 && now >= reap_at {
            pending.reap_one();
            reap_at = now + 100 * scale;
        }
        if slack_us > 25_000 && pending.handles.iter().all(|&handle| handle == 0) {
            // The normal rCore wakeup tick is 10 ms. Leave at least one tick
            // of margin, then pace near the boundary using mtime.
            sleep((slack_us / 1000 - 12) as usize);
        }
        now = clock();
    }
}

fn await_shared(target: u64) {
    while clock() < target {
        yield_();
    }
}

fn single(case: &Case<'_>, initial: DeviceInfo, origin: u64, scale: u64) -> (u32, DeviceInfo, DeviceInfo) {
    let start = origin + u64::from(case.start) * scale;
    let end = origin + u64::from(case.end) * scale;
    let mut first = (case.start == 0).then_some(initial);
    let mut attempts = 0;
    let mut pending = Pending::new();
    for (index, offer) in case.offers.iter().enumerate() {
        let target = origin + u64::from(offer.planned) * scale;
        if first.is_none() && start <= target {
            await_time(start, &mut pending, scale);
            first = Some(qpu_info().unwrap());
        }
        await_time(target, &mut pending, scale);
        if !pending.submit(index as u32 + 1, offer, end) {
            break;
        }
        attempts += 1;
    }
    if case.batch {
        qpu_test_gate(false).unwrap();
    }
    let first = first.unwrap_or_else(|| {
        await_time(start, &mut pending, scale);
        qpu_info().unwrap()
    });
    await_time(end, &mut pending, scale);
    let last = qpu_info().unwrap();
    pending.drain();
    (attempts, first, last)
}

fn worker(case: &Case<'_>, owner: u32, origin: u64, end: u64) -> ! {
    let mut pending = Pending::new();
    let mut attempts = 0;
    await_shared(origin);
    for (index, offer) in case.offers.iter().enumerate().filter(|(_, job)| job.owner == owner) {
        if !pending.submit(index as u32 + 1, offer, end) {
            break;
        }
        attempts += 1;
    }
    pending.drain();
    exit(attempts);
}

fn burst(case: &Case<'_>, origin: u64, scale: u64) -> (u32, DeviceInfo) {
    assert_eq!(case.start, 0);
    let end = origin + u64::from(case.end) * scale;
    let mut children = [0; MAX_OWNERS as usize];
    for owner in 1..=case.owners {
        let pid = fork();
        if pid == 0 {
            worker(case, owner, origin, end);
        }
        assert!(pid > 0);
        children[(owner - 1) as usize] = pid as usize;
    }
    assert!(clock() < origin, "forks missed burst release time");
    await_shared(end);
    let last = qpu_info().unwrap();
    let mut attempts = 0;
    for pid in children.into_iter().take(case.owners as usize) {
        let mut status = -1;
        assert_eq!(waitpid(pid, &mut status), pid as isize);
        assert!(status >= 0, "burst worker failed");
        attempts += status as u32;
    }
    (attempts, last)
}

fn replay(case: &Case<'_>, status: DeviceInfo) {
    let scale = status.host_hz / status.device_hz;
    let threshold = u64::from(case.threshold) * scale;
    qpu_configure(case.policy, threshold, case.capacity as usize).unwrap();
    qpu_trace_start().unwrap();
    if case.batch {
        qpu_test_gate(true).unwrap();
    }
    let initial = qpu_info().unwrap();
    let lead = if case.owners == 1 { 500 * scale } else { status.host_hz / 50 };
    let origin = initial.now + lead;
    let (attempts, first, last) = if case.owners == 1 {
        single(case, initial, origin, scale)
    } else {
        let (attempts, last) = burst(case, origin, scale);
        (attempts, initial, last)
    };
    let final_status = qpu_info().unwrap();
    qpu_trace_stop().unwrap();

    println!("QPB_CASE {} {} {} {} {}", case.id, case.policy, origin, threshold, scale);
    user_lib::print!("QPB_TRACE ");
    for byte in case.digest {
        user_lib::print!("{:02x}", byte);
    }
    println!("");
    println!("QPB_WINDOW {} {} {} {}", first.now, first.busy_cycles, last.now, last.busy_cycles);
    println!("QPB_COUNTER {} {} {} {}", attempts,
        final_status.busy_cycles.wrapping_sub(initial.busy_cycles),
        final_status.irq_completions.wrapping_sub(initial.irq_completions),
        final_status.resets.wrapping_sub(initial.resets));
    loop {
        let event = qpu_trace_read().unwrap().unwrap();
        println!("QPB_EVT {} {} {} {} {} {} {}", event.kind, event.time, event.tag,
            event.device_id, event.value, event.queued, event.duration);
        if event.kind == END {
            break;
        }
    }
    println!("QPB_DONE {}", case.id);
}

#[unsafe(no_mangle)]
fn main() -> i32 {
    let status = qpu_info().unwrap();
    assert!(status.available != 0 && status.host_hz >= status.device_hz);
    assert_eq!(status.host_hz % status.device_hz, 0);
    println!("QPB_CLOCK {} {}", status.host_hz, status.device_hz);
    let fd = open("qpu-tape\0", OpenFlags::RDONLY);
    assert!(fd >= 0, "no workload tape in easy-fs");
    let tape = Tape(fd as usize);
    assert_eq!(tape.word(), TAPE_MAGIC);
    let cases = tape.word();
    // SAFETY: this init thread exclusively owns the buffer for the full replay.
    let storage = unsafe { &mut *core::ptr::addr_of_mut!(OFFERS) };
    for id in 1..=cases {
        replay(&Case::read(&tape, id, storage), status);
    }
    assert_eq!(read(tape.0, &mut [0]), 0, "unexpected trailing workload data");
    println!("QPB_PASSED {}", cases);
    0
}
