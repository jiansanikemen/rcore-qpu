#![no_std]
#![no_main]

#[macro_use]
extern crate user_lib;

use user_lib::qpu::*;
use user_lib::{exit, fork, sleep, thread_create, waitpid};

fn desc(tag: u32, estimate: u32, actual: u32) -> JobDesc {
    JobDesc {
        circuit_tag: tag,
        seed: 0x2c75_a331 ^ tag,
        n_qubits: 8,
        depth: 4,
        shots: 16,
        estimated_ticks: estimate,
        actual_ticks: actual,
    }
}

fn completed(handle: JobHandle, desc: &JobDesc) {
    assert_eq!(qpu_wait(handle), Ok(COMPLETED));
    let outcome = qpu_get_result(handle).unwrap();
    assert_eq!(outcome.state, COMPLETED);
    assert_eq!(outcome.device_error, 0);
    assert_eq!(outcome.error, 0);
    assert_eq!(outcome.result, desc.seed ^ (handle >> 8) as u32);
    assert_eq!(qpu_query(handle), Err(ESTALE));
    assert_eq!(qpu_get_result(handle).err(), Some(ESTALE));
}

fn child_ok(pid: isize) {
    assert!(pid > 0);
    let mut status = -1;
    assert_eq!(waitpid(pid as usize, &mut status), pid);
    assert_eq!(status, 0);
}

fn normal_irq() {
    let before = qpu_info().unwrap();
    let job = desc(1, 200_000, 200_000);
    let handle = qpu_submit(&job).unwrap();
    assert_eq!(qpu_query(handle), Ok(RUNNING));
    assert_eq!(qpu_get_result(handle).err(), Some(EAGAIN));

    let mut cpu_total = 0_u32;
    for value in 0..1000 {
        cpu_total += core::hint::black_box(value);
    }
    assert_eq!(cpu_total, 499_500);
    completed(handle, &job);

    let after = qpu_info().unwrap();
    assert_eq!(after.irq_completions - before.irq_completions, 1);
    assert_eq!(after.blocked_waits - before.blocked_waits, 1);
    assert_eq!(after.wakeups - before.wakeups, 1);
    assert_eq!(after.busy_cycles.wrapping_sub(before.busy_cycles), 200_000);
    println!("QPU PASS async submit, CPU work, blocked wait and PLIC wakeup");
}

fn already_done() {
    let job = desc(2, 1000, 1000);
    let handle = qpu_submit(&job).unwrap();
    sleep(30);
    assert_eq!(qpu_query(handle), Ok(COMPLETED));
    let before = qpu_info().unwrap().blocked_waits;
    completed(handle, &job);
    assert_eq!(qpu_info().unwrap().blocked_waits, before);
    println!("QPU PASS completion before wait");
}

fn raw(id: usize, arg0: usize, arg1: usize) -> isize {
    let mut result: isize;
    unsafe {
        core::arch::asm!(
            "ecall",
            inlateout("a0") arg0 => result,
            in("a1") arg1,
            in("a2") 0,
            in("a7") id,
        );
    }
    result
}

#[repr(C, align(4096))]
struct PagePair([u8; 8192]);

static mut CROSS_PAGE: PagePair = PagePair([0; 8192]);
static IMMUTABLE: [u8; 16] = *b"readonly output!";

fn pointers() {
    assert_eq!(raw(SUBMIT, 0, 0), EFAULT);
    assert_eq!(raw(SUBMIT, usize::MAX - 4, 0), EFAULT);
    assert_eq!(raw(SUBMIT, 0x1000_9000, 0), EFAULT);
    let mut job = desc(3, 400, 400);
    job.actual_ticks = 0;
    assert_eq!(qpu_submit(&job), Err(EINVAL));
    job.actual_ticks = MAX_EXEC_TICKS + 1;
    assert_eq!(qpu_submit(&job), Err(EINVAL));
    job.actual_ticks = 400;

    let base = core::ptr::addr_of_mut!(CROSS_PAGE).cast::<u8>();
    let address = unsafe { base.add(4096 - 3) };
    unsafe { address.cast::<JobDesc>().write_unaligned(job) };
    let raw_handle = raw(SUBMIT, address as usize, 0);
    assert!(raw_handle > 0);
    let handle = raw_handle as u64;
    assert_eq!(qpu_wait(handle), Ok(COMPLETED));
    assert_eq!(raw(GET_RESULT, raw_handle as usize, 0), EFAULT);
    assert_eq!(raw(GET_RESULT, raw_handle as usize, IMMUTABLE.as_ptr() as usize), EFAULT);
    assert_eq!(qpu_query(handle), Ok(COMPLETED));
    assert_eq!(raw(GET_RESULT, raw_handle as usize, address as usize), 0);
    let outcome = unsafe { address.cast::<JobResult>().read_unaligned() };
    assert_eq!(outcome.result, job.seed ^ (handle >> 8) as u32);

    let fresh = qpu_submit(&job).unwrap();
    assert_eq!(fresh & 0xff, handle & 0xff);
    assert_eq!(qpu_query(handle), Err(ESTALE));
    completed(fresh, &job);
    println!("QPU PASS checked cross-page copy, failed copy keeps result, stale generation");
}

fn isolation() {
    let parent_job = desc(4, 120_000, 120_000);
    let parent_handle = qpu_submit(&parent_job).unwrap();
    let pid = fork();
    if pid == 0 {
        assert_eq!(qpu_query(parent_handle), Err(EPERM));
        assert_eq!(qpu_wait(parent_handle), Err(EPERM));
        assert_eq!(qpu_get_result(parent_handle).err(), Some(EPERM));
        let own = desc(5, 2000, 2000);
        completed(qpu_submit(&own).unwrap(), &own);
        exit(0);
    }
    completed(parent_handle, &parent_job);
    child_ok(pid);
    println!("QPU PASS concurrent owner isolation and independent completion");
}

fn limits() {
    qpu_configure(FCFS, 0, 2).unwrap();
    let blocker = desc(6, 150_000, 150_000);
    let short = desc(7, 1000, 1000);
    let first = qpu_submit(&blocker).unwrap();
    let second = qpu_submit(&short).unwrap();
    let third = qpu_submit(&short).unwrap();
    assert_eq!(qpu_info().unwrap().queued, 2);
    assert_eq!(qpu_submit(&short), Err(EAGAIN));
    assert_eq!(qpu_configure(SJF, 0, 2), Err(EBUSY));
    completed(first, &blocker);
    completed(second, &short);
    completed(third, &short);

    let mut handles = [0; MAX_PER_OWNER];
    for handle in &mut handles {
        *handle = qpu_submit(&short).unwrap();
        assert_eq!(qpu_wait(*handle), Ok(COMPLETED));
    }
    assert_eq!(qpu_submit(&short), Err(ENOSPC));
    for handle in handles {
        completed(handle, &short);
    }
    println!("QPU PASS queue capacity and unreaped owner quota");
}

fn dying_waiter(handle: usize) -> ! {
    let _ = qpu_wait(handle as u64);
    panic!("exited process's QPU waiter resumed");
}

fn exit_cleanup() {
    qpu_configure(FCFS, 0, 8).unwrap();
    qpu_trace_start().unwrap();
    let before = qpu_info().unwrap().blocked_waits;
    let pid = fork();
    if pid == 0 {
        let running = qpu_submit(&desc(21, 200_000, 200_000)).unwrap();
        qpu_submit(&desc(22, 1000, 1000)).unwrap();
        assert!(thread_create(dying_waiter as *const () as usize, running as usize) > 0);
        sleep(30);
        assert_eq!(qpu_info().unwrap().blocked_waits, before + 1);
        exit(0);
    }
    child_ok(pid);
    let sentinel = desc(23, 1000, 1000);
    completed(qpu_submit(&sentinel).unwrap(), &sentinel);
    qpu_trace_stop().unwrap();
    let mut canceled = false;
    let mut orphan_done = false;
    let mut end = false;
    while let Some(event) = qpu_trace_read().unwrap() {
        match (event.kind, event.tag) {
            (DISPATCH, 22) => panic!("exited process's queued job dispatched"),
            (FAIL, 22) => canceled = event.value == (-ECANCELED) as u32,
            (COMPLETE, 21) => orphan_done = true,
            (REAP, 21) => panic!("orphan result was copied to a process"),
            (END, _) => {
                assert_eq!(event.value, 0);
                end = true;
                break;
            }
            _ => {}
        }
    }
    assert!(canceled && orphan_done && end);
    println!("QPU PASS process exit cancels queued work and drains running orphan");
}

fn ordering(policy: u32, expected_second: u32) {
    let host_hz = qpu_info().unwrap().host_hz;
    let threshold = if policy == AGING { host_hz / 20 } else { 0 };
    qpu_configure(policy, threshold, 8).unwrap();
    qpu_trace_start().unwrap();
    let jobs = [
        desc(31, 30_000, 180_000),
        desc(32, 20_000, 1000),
        desc(33, 20_000, 500),
        desc(34, 500, 4000),
    ];
    let baseline = qpu_info().unwrap();
    let scale = baseline.host_hz / baseline.device_hz;
    assert_eq!(scale * baseline.device_hz, baseline.host_hz);
    let handles = jobs.map(|job| qpu_submit(&job).unwrap());
    for (handle, job) in handles.into_iter().zip(jobs.iter()) {
        completed(handle, job);
    }
    // All four jobs have reaped before the measurement boundary. BUSY is
    // constant up to the next session, so this is also the window delta.
    let busy_cycles = qpu_info().unwrap().busy_cycles.wrapping_sub(baseline.busy_cycles);
    assert!(qpu_info().unwrap().now < baseline.now + 500_000 * scale);
    sleep(500);
    qpu_trace_stop().unwrap();
    println!("QPU_CASE {} {} {} {}", policy, baseline.now, threshold, scale);
    println!("QPU_WINDOW {} {}", policy, busy_cycles);
    let expected = if expected_second == 34 { [31, 34, 32, 33] } else { [31, 32, 33, 34] };
    let mut dispatches = 0;
    let mut end = false;
    while let Some(event) = qpu_trace_read().unwrap() {
        println!("QPU_EVT {} {} {} {} {} {} {} {}", policy, event.kind, event.time,
            event.tag, event.device_id, event.value, event.queued, event.duration);
        if event.kind == DISPATCH {
            assert_eq!(event.tag, expected[dispatches]);
            dispatches += 1;
        }
        if event.kind == END {
            assert_eq!(event.value, 0);
            assert_eq!(event.duration, 185_500);
            end = true;
            break;
        }
    }
    assert_eq!(dispatches, 4);
    assert!(end);
    println!("QPU PASS dispatch policy {}", policy);
}

fn timeout() {
    match qpu_test_drop_irq() {
        Ok(()) => {}
        Err(ENOSYS) => {
            println!("QPU SKIP timeout injection requires QPU_TEST=1");
            return;
        }
        Err(error) => panic!("arm timeout injection: {}", error),
    }
    let before = qpu_info().unwrap();
    let stalled = qpu_submit(&desc(41, 200, 200)).unwrap();
    let next = desc(42, 2000, 2000);
    let following = qpu_submit(&next).unwrap();
    assert_eq!(qpu_wait(stalled), Ok(FAILED));
    let outcome = qpu_get_result(stalled).unwrap();
    assert_eq!(outcome.state, FAILED);
    assert_eq!(outcome.error, ETIMEDOUT as i32);
    completed(following, &next);
    let after = qpu_info().unwrap();
    assert_eq!(after.resets - before.resets, 1);
    assert_eq!(after.irq_completions - before.irq_completions, 1);
    assert_eq!(after.busy_cycles.wrapping_sub(before.busy_cycles), 2200);
    println!("QPU PASS real device IRQ masked, timeout reset, next IRQ completed");
}

#[unsafe(no_mangle)]
fn main() -> i32 {
    let status = qpu_info().unwrap();
    if status.available == 0 {
        assert_eq!(qpu_submit(&desc(0, 1, 1)), Err(ENODEV));
        println!("QPU_ABSENT_OK");
        return 0;
    }

    assert_eq!(status.device_hz, 1_000_000);
    println!("QPU_CLOCK {} {}", status.host_hz, status.device_hz);
    normal_irq();
    already_done();
    pointers();
    isolation();
    limits();
    exit_cleanup();
    ordering(FCFS, 32);
    ordering(SJF, 34);
    ordering(AGING, 32);
    timeout();
    println!("QPU_TESTS_PASSED");
    0
}
