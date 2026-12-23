//! Asynchronous jobs and single-slot scheduling for the course QPU.

mod mmio;
mod trace;

use crate::board::{QPU_HZ, qpu_irq_pending};
use crate::device_tree::clock_freq;
use crate::qpu_abi::*;
use crate::sync::UPIntrFreeCell;
use crate::task::{
    ProcessControlBlock, TaskControlBlock, TaskStatus, block_current_task, current_process,
    current_task, schedule, wakeup_task,
};
use alloc::{sync::{Arc, Weak}, vec::Vec};
use lazy_static::lazy_static;
use trace::Trace;

const DEFAULT_CAPACITY: usize = 16;
const WAITERS_PER_JOB: usize = 16;
const SLOT_BITS: u32 = 8;
const SLOT_MASK: u64 = (1 << SLOT_BITS) - 1;
const GRACE_MS: u64 = 50;

fn now() -> u64 {
    crate::timer::get_time() as u64
}

fn grace_ticks() -> u64 {
    (clock_freq() as u64 * GRACE_MS).div_ceil(1000)
}

#[derive(Clone, Copy)]
enum Policy {
    Fcfs,
    Sjf,
    Aging { threshold: u64 },
}

impl Policy {
    fn key(self, job: &Job, at: u64) -> (u32, u32) {
        match self {
            Self::Fcfs => (0, job.id),
            Self::Aging { threshold } if at.saturating_sub(job.arrival) >= threshold => (0, job.id),
            Self::Sjf | Self::Aging { .. } => (job.estimate, job.id),
        }
    }

    fn info(self) -> (u32, u64) {
        match self {
            Self::Fcfs => (FCFS, 0),
            Self::Sjf => (SJF, 0),
            Self::Aging { threshold } => (AGING, threshold),
        }
    }
}

struct Job {
    handle: u64,
    id: u32,
    owner: Option<Weak<ProcessControlBlock>>,
    arrival: u64,
    tag: u32,
    estimate: u32,
    exec_ticks: u32,
    seed: u32,
    outcome: JobResult,
    waiters: Vec<Weak<TaskControlBlock>>,
}

impl Job {
    fn owned_by(&self, owner: &Arc<ProcessControlBlock>) -> bool {
        self.owner
            .as_ref()
            .is_some_and(|current| current.as_ptr() == Arc::as_ptr(owner))
    }

    fn event(&self, kind: u32, time: u64) -> TraceEvent {
        TraceEvent {
            time,
            kind,
            handle: self.handle,
            tag: self.tag,
            device_id: self.id,
            ..TraceEvent::default()
        }
    }
}

#[derive(Clone, Copy)]
enum Device {
    Absent,
    Ready,
    Draining { deadline: u64 },
    Offline,
}

impl Device {
    fn accepts_jobs(self) -> bool {
        matches!(self, Self::Ready | Self::Draining { .. })
    }
}

struct Active {
    slot: usize,
    deadline: u64,
}

struct Qpu {
    device: Device,
    policy: Policy,
    capacity: usize,
    next_id: u32,
    jobs: Vec<Option<Job>>,
    active: Option<Active>,
    trace: Option<Trace>,
    irq_completions: u64,
    resets: u64,
    blocked_waits: u64,
    wakeups: u64,
    #[cfg(feature = "qpu-test")]
    drop_next_irq: bool,
    #[cfg(feature = "qpu-test")]
    dispatch_held: bool,
}

impl Qpu {
    fn new() -> Self {
        let mut jobs = Vec::with_capacity(MAX_JOBS);
        jobs.resize_with(MAX_JOBS, || None);
        Self {
            device: Device::Absent,
            policy: Policy::Fcfs,
            capacity: DEFAULT_CAPACITY,
            next_id: 0,
            jobs,
            active: None,
            trace: None,
            irq_completions: 0,
            resets: 0,
            blocked_waits: 0,
            wakeups: 0,
            #[cfg(feature = "qpu-test")]
            drop_next_irq: false,
            #[cfg(feature = "qpu-test")]
            dispatch_held: false,
        }
    }

    fn record(&mut self, event: TraceEvent) {
        if let Some(trace) = self.trace.as_mut() {
            trace.push(event);
        }
    }

    fn empty(&self) -> bool {
        self.jobs.iter().all(Option::is_none)
    }

    fn queued(&self) -> usize {
        self.jobs
            .iter()
            .flatten()
            .filter(|job| job.outcome.state == QUEUED)
            .count()
    }

    fn locate(&self, handle: u64, owner: &Arc<ProcessControlBlock>) -> Result<usize, isize> {
        let slot = (handle & SLOT_MASK) as usize;
        let job = self.jobs.get(slot).and_then(Option::as_ref).ok_or(ESTALE)?;
        if job.handle != handle {
            return Err(ESTALE);
        }
        if !job.owned_by(owner) {
            return Err(EPERM);
        }
        Ok(slot)
    }

    fn accept(&mut self, owner: &Arc<ProcessControlBlock>, desc: JobDesc, enter: u64) -> isize {
        let result = self.allocate(owner, desc, enter);
        match result {
            Ok(handle) => {
                self.dispatch();
                handle as isize
            }
            Err(error) => {
                let time = now();
                self.record(TraceEvent {
                    time,
                    duration: time.saturating_sub(enter),
                    tag: desc.circuit_tag,
                    kind: REJECT,
                    value: (-error) as u32,
                    ..TraceEvent::default()
                });
                error
            }
        }
    }

    fn allocate(
        &mut self,
        owner: &Arc<ProcessControlBlock>,
        desc: JobDesc,
        enter: u64,
    ) -> Result<u64, isize> {
        if !self.device.accepts_jobs() {
            return Err(ENODEV);
        }
        if !(1..=64).contains(&desc.n_qubits)
            || !(1..=(1 << 20)).contains(&desc.depth)
            || !(1..=(1 << 20)).contains(&desc.shots)
            || desc.estimated_ticks == 0
            || !(1..=MAX_EXEC_TICKS).contains(&desc.actual_ticks)
        {
            return Err(EINVAL);
        }
        if self.jobs.iter().flatten().filter(|job| job.owned_by(owner)).count() >= MAX_PER_OWNER {
            return Err(ENOSPC);
        }
        if self.queued() >= self.capacity {
            return Err(EAGAIN);
        }
        let slot = self.jobs.iter().position(Option::is_none).ok_or(ENOSPC)?;
        let id = self.next_id.checked_add(1).ok_or(EOVERFLOW)?;
        self.next_id = id;
        let handle = (u64::from(id) << SLOT_BITS) | slot as u64;
        let arrival = now();
        let job = Job {
            handle,
            id,
            owner: Some(Arc::downgrade(owner)),
            arrival,
            tag: desc.circuit_tag,
            estimate: desc.estimated_ticks,
            exec_ticks: desc.actual_ticks,
            seed: desc.seed,
            outcome: JobResult { state: QUEUED, ..JobResult::default() },
            waiters: Vec::new(),
        };
        let mut event = job.event(ACCEPT, arrival);
        event.duration = arrival.saturating_sub(enter);
        self.jobs[slot] = Some(job);
        self.record(event);
        Ok(handle)
    }

    fn dispatch(&mut self) {
        #[cfg(feature = "qpu-test")]
        if self.dispatch_held {
            return;
        }
        if self.active.is_some() || !matches!(self.device, Device::Ready) {
            return;
        }
        let select_start = now();
        let mut queued = 0;
        let mut selected = None;
        for (slot, job) in self.jobs.iter().enumerate() {
            let Some(job) = job.as_ref().filter(|job| job.outcome.state == QUEUED) else {
                continue;
            };
            queued += 1;
            let key = self.policy.key(job, select_start);
            if selected.is_none_or(|(_, best)| key < best) {
                selected = Some((slot, key));
            }
        }
        let Some((slot, _)) = selected else {
            return;
        };
        if mmio::status() != mmio::IDLE || mmio::pending() {
            self.reset();
            if !matches!(self.device, Device::Ready) {
                return;
            }
        }
        let job = self.jobs[slot].as_mut().unwrap();
        let started = now();
        let service = (u64::from(job.exec_ticks) * clock_freq() as u64).div_ceil(QPU_HZ);
        self.active = Some(Active {
            slot,
            deadline: started.saturating_add(service).saturating_add(grace_ticks()),
        });
        job.outcome.state = RUNNING;
        let mut event = job.event(DISPATCH, select_start);
        event.duration = started.saturating_sub(select_start);
        event.queued = queued;
        #[cfg(feature = "qpu-test")]
        if core::mem::take(&mut self.drop_next_irq) {
            mmio::irq_enable(false);
        }
        mmio::start(job.id, job.exec_ticks, job.seed);
        self.record(event);
    }

    fn finish(&mut self, slot: usize, outcome: JobResult, irq_start: Option<u64>) {
        let done = now();
        let job = self.jobs[slot].as_mut().unwrap();
        job.outcome = outcome;
        let (kind, value) = if outcome.state == COMPLETED {
            (COMPLETE, outcome.result)
        } else {
            (FAIL, (-outcome.error) as u32)
        };
        let mut event = job.event(kind, done);
        event.value = value;
        if let Some(start) = irq_start {
            event.duration = done.saturating_sub(start);
        }

        for waiter in job.waiters.drain(..).filter_map(|waiter| waiter.upgrade()) {
            let live = {
                let inner = waiter.inner_exclusive_access();
                inner.res.is_some() && inner.task_status == TaskStatus::Blocked
            };
            if live {
                self.wakeups += 1;
                wakeup_task(waiter);
            }
        }
        if job.owner.is_none() {
            self.jobs[slot] = None;
        }
        self.record(event);
    }

    fn offline(&mut self) {
        self.device = Device::Offline;
        for slot in 0..self.jobs.len() {
            if self.jobs[slot].as_ref().is_some_and(|job| job.outcome.state == QUEUED) {
                self.finish(slot, failed(EIO, 0), None);
            }
        }
    }

    fn reset(&mut self) {
        self.resets += 1;
        if !mmio::reset() {
            self.offline();
        } else if qpu_irq_pending() {
            self.device = Device::Draining { deadline: now().saturating_add(grace_ticks()) };
        } else {
            self.device = Device::Ready;
        }
    }

    fn check_drain(&mut self, at: u64) {
        if let Device::Draining { deadline } = self.device {
            if !qpu_irq_pending() {
                self.device = Device::Ready;
                self.dispatch();
            } else if at >= deadline {
                mmio::irq_enable(false);
                self.offline();
            }
        }
    }

    fn check_timeout(&mut self, at: u64) {
        self.check_drain(at);
        if self.active.as_ref().is_some_and(|active| at >= active.deadline) {
            let active = self.active.take().unwrap();
            self.finish(active.slot, failed(ETIMEDOUT, 0), None);
            self.reset();
            self.dispatch();
        }
    }

    fn release_owner(&mut self, owner: &Arc<ProcessControlBlock>) {
        for slot in 0..self.jobs.len() {
            let Some(job) = self.jobs[slot].as_mut().filter(|job| job.owned_by(owner)) else {
                continue;
            };
            job.owner = None;
            job.waiters.clear();
            match job.outcome.state {
                RUNNING => {}
                QUEUED => self.finish(slot, failed(ECANCELED, 0), None),
                _ => self.jobs[slot] = None,
            }
        }
        if self.trace.as_ref().is_some_and(|trace| trace.owned_by(owner)) {
            self.trace = None;
            #[cfg(feature = "qpu-test")]
            if core::mem::take(&mut self.dispatch_held) {
                self.dispatch();
            }
        }
    }
}

fn failed(error: isize, device_error: u32) -> JobResult {
    JobResult { state: FAILED, error: error as i32, device_error, result: 0 }
}

lazy_static! {
    static ref QPU: UPIntrFreeCell<Qpu> = unsafe { UPIntrFreeCell::new(Qpu::new()) };
}

pub fn init(present: bool) -> bool {
    // Initialize the table before the first timer interrupt, also on plain virt.
    let mut qpu = QPU.exclusive_access();
    if !present || mmio::version() != 0x0001_0000 || !mmio::reset() {
        return false;
    }
    qpu.device = Device::Ready;
    true
}

pub(crate) enum Irq {
    Spurious,
    Invalid { start: u64 },
    Terminal { start: u64, registers: mmio::Terminal },
}

pub fn read_irq() -> Irq {
    let start = now();
    if !mmio::pending() {
        return Irq::Spurious;
    }
    let status = mmio::status();
    match status {
        mmio::DONE | mmio::ERROR => Irq::Terminal { start, registers: mmio::acknowledge(status) },
        _ => Irq::Invalid { start },
    }
}

pub fn complete_irq(irq: Irq) {
    mmio::fence();
    QPU.exclusive_session(|qpu| {
        if matches!(irq, Irq::Spurious) {
            qpu.check_drain(now());
            return;
        }
        let Some(active) = qpu.active.take() else {
            if qpu.device.accepts_jobs() && matches!(irq, Irq::Invalid { .. }) {
                qpu.reset();
            }
            qpu.check_drain(now());
            qpu.dispatch();
            return;
        };
        let expected = qpu.jobs[active.slot].as_ref().unwrap().id;
        match irq {
            Irq::Terminal { start, registers } if registers.id == expected => {
                qpu.irq_completions += 1;
                let outcome = if registers.status == mmio::DONE {
                    JobResult {
                        state: COMPLETED,
                        result: registers.result,
                        device_error: registers.error,
                        error: 0,
                    }
                } else {
                    failed(EIO, registers.error)
                };
                qpu.finish(active.slot, outcome, Some(start));
            }
            Irq::Terminal { start, registers } => {
                qpu.finish(active.slot, failed(EIO, registers.error), Some(start));
                qpu.reset();
            }
            Irq::Invalid { start } => {
                qpu.finish(active.slot, failed(EIO, 0), Some(start));
                qpu.reset();
            }
            Irq::Spurious => unreachable!(),
        }
        qpu.dispatch();
    });
}

pub fn check_timeout() {
    QPU.exclusive_session(|qpu| qpu.check_timeout(now()));
}

pub fn release_owner(owner: &Arc<ProcessControlBlock>) {
    QPU.exclusive_session(|qpu| qpu.release_owner(owner));
}

pub fn submit(desc: JobDesc, entered: u64) -> isize {
    QPU.exclusive_session(|qpu| qpu.accept(&current_process(), desc, entered))
}

pub fn query(handle: u64) -> isize {
    QPU.exclusive_session(|qpu| match qpu.locate(handle, &current_process()) {
        Ok(slot) => qpu.jobs[slot].as_ref().unwrap().outcome.state as isize,
        Err(error) => error,
    })
}

pub fn wait(handle: u64) -> isize {
    loop {
        let mut qpu = QPU.exclusive_access();
        let slot = match qpu.locate(handle, &current_process()) {
            Ok(slot) => slot,
            Err(error) => return error,
        };
        let job = qpu.jobs[slot].as_mut().unwrap();
        let state = job.outcome.state;
        if state == COMPLETED || state == FAILED {
            return state as isize;
        }
        if job.waiters.len() == WAITERS_PER_JOB {
            return EAGAIN;
        }
        job.waiters.push(Arc::downgrade(&current_task().unwrap()));
        qpu.blocked_waits += 1;
        let context = block_current_task();
        drop(qpu);
        schedule(context);
    }
}

pub fn get_result(handle: u64, copy: impl FnOnce(&JobResult) -> Result<(), isize>) -> isize {
    QPU.exclusive_session(|qpu| {
        let slot = match qpu.locate(handle, &current_process()) {
            Ok(slot) => slot,
            Err(error) => return error,
        };
        let job = qpu.jobs[slot].as_ref().unwrap();
        if job.outcome.state != COMPLETED && job.outcome.state != FAILED {
            return EAGAIN;
        }
        if let Err(error) = copy(&job.outcome) {
            return error;
        }
        let event = job.event(REAP, now());
        qpu.jobs[slot] = None;
        qpu.record(event);
        0
    })
}

pub fn configure(policy: usize, threshold: u64, capacity: usize) -> isize {
    let selected = match (policy as u64, threshold) {
        (p, 0) if p == u64::from(FCFS) => Policy::Fcfs,
        (p, 0) if p == u64::from(SJF) => Policy::Sjf,
        (p, a) if p == u64::from(AGING) && a > 0 => Policy::Aging { threshold: a },
        _ => return EINVAL,
    };
    if !(1..=MAX_PENDING).contains(&capacity) {
        return EINVAL;
    }
    QPU.exclusive_session(|qpu| {
        if !qpu.device.accepts_jobs() {
            return ENODEV;
        }
        if !qpu.empty() || qpu.trace.is_some() {
            return EBUSY;
        }
        qpu.policy = selected;
        qpu.capacity = capacity;
        0
    })
}

pub fn info() -> DeviceInfo {
    QPU.exclusive_session(|qpu| {
        let (policy, threshold) = qpu.policy.info();
        DeviceInfo {
            now: now(),
            host_hz: clock_freq() as u64,
            device_hz: QPU_HZ,
            busy_cycles: if matches!(qpu.device, Device::Absent) { 0 } else { mmio::busy_cycles() },
            threshold,
            available: u32::from(qpu.device.accepts_jobs()),
            policy,
            capacity: qpu.capacity as u32,
            queued: qpu.queued() as u32,
            irq_completions: qpu.irq_completions,
            resets: qpu.resets,
            blocked_waits: qpu.blocked_waits,
            wakeups: qpu.wakeups,
        }
    })
}

pub fn trace_start() -> isize {
    QPU.exclusive_session(|qpu| {
        if !qpu.device.accepts_jobs() {
            return ENODEV;
        }
        if !qpu.empty() || qpu.trace.is_some() {
            return EBUSY;
        }
        qpu.trace = Some(Trace::new(&current_process()));
        0
    })
}

pub fn trace_read(copy: impl FnOnce(&TraceEvent) -> Result<(), isize>) -> isize {
    QPU.exclusive_session(|qpu| {
        let Some(trace) = qpu.trace.as_mut() else {
            return ESTALE;
        };
        if !trace.owned_by(&current_process()) {
            return EPERM;
        }
        let Some(event) = trace.peek() else {
            return 0;
        };
        if let Err(error) = copy(&event) {
            return error;
        }
        if event.kind == END {
            qpu.trace = None;
        } else {
            trace.pop();
        }
        1
    })
}

pub fn trace_stop() -> isize {
    QPU.exclusive_session(|qpu| {
        #[cfg(feature = "qpu-test")]
        if qpu.dispatch_held {
            return EBUSY;
        }
        let empty = qpu.empty();
        let Some(trace) = qpu.trace.as_mut() else {
            return ESTALE;
        };
        if !trace.owned_by(&current_process()) {
            return EPERM;
        }
        if !empty {
            return EBUSY;
        }
        trace.stop();
        0
    })
}

#[cfg(feature = "qpu-test")]
pub fn test_drop_irq() -> isize {
    QPU.exclusive_session(|qpu| {
        if !matches!(qpu.device, Device::Ready) {
            return ENODEV;
        }
        if !qpu.empty() || qpu.drop_next_irq {
            return EBUSY;
        }
        qpu.drop_next_irq = true;
        0
    })
}

#[cfg(feature = "qpu-test")]
pub fn test_gate(hold: bool) -> isize {
    QPU.exclusive_session(|qpu| {
        if !qpu.trace.as_ref().is_some_and(|trace| trace.owned_by(&current_process())) {
            return EPERM;
        }
        if (hold && !qpu.empty()) || hold == qpu.dispatch_held {
            return EBUSY;
        }
        qpu.dispatch_held = hold;
        if !hold {
            qpu.dispatch();
        }
        0
    })
}
