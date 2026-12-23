//! Fixed-width course QPU ABI shared by the kernel and user library.

pub const SUBMIT: usize = 4000;
pub const QUERY: usize = 4001;
pub const WAIT: usize = 4002;
pub const GET_RESULT: usize = 4003;
pub const CONFIGURE: usize = 4004;
pub const INFO: usize = 4005;
pub const TRACE_START: usize = 4006;
pub const TRACE_READ: usize = 4007;
pub const TRACE_STOP: usize = 4008;
pub const TEST_DROP_IRQ: usize = 4009;
pub const TEST_GATE: usize = 4010;

pub const EIO: isize = -5;
pub const EAGAIN: isize = -11;
pub const EFAULT: isize = -14;
pub const EBUSY: isize = -16;
pub const EPERM: isize = -1;
pub const ENODEV: isize = -19;
pub const EINVAL: isize = -22;
pub const ENOSPC: isize = -28;
pub const ENOSYS: isize = -38;
pub const EOVERFLOW: isize = -75;
pub const ETIMEDOUT: isize = -110;
pub const ESTALE: isize = -116;
pub const ECANCELED: isize = -125;

pub const QUEUED: u32 = 1;
pub const RUNNING: u32 = 2;
pub const COMPLETED: u32 = 3;
pub const FAILED: u32 = 4;

pub const FCFS: u32 = 0;
pub const SJF: u32 = 1;
pub const AGING: u32 = 2;

pub const ACCEPT: u32 = 1;
pub const REJECT: u32 = 2;
pub const DISPATCH: u32 = 3;
pub const COMPLETE: u32 = 4;
pub const FAIL: u32 = 5;
pub const REAP: u32 = 6;
pub const END: u32 = 7;

pub const MAX_PENDING: usize = 32;
pub const MAX_JOBS: usize = 64;
pub const MAX_PER_OWNER: usize = 16;
pub const MAX_EXEC_TICKS: u32 = 1_000_000;

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct JobDesc {
    pub circuit_tag: u32,
    pub seed: u32,
    pub n_qubits: u32,
    pub depth: u32,
    pub shots: u32,
    pub estimated_ticks: u32,
    pub actual_ticks: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct JobResult {
    pub state: u32,
    pub result: u32,
    pub error: i32,
    pub device_error: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct DeviceInfo {
    pub now: u64,
    pub host_hz: u64,
    pub device_hz: u64,
    pub busy_cycles: u64,
    pub threshold: u64,
    pub available: u32,
    pub policy: u32,
    pub capacity: u32,
    pub queued: u32,
    pub irq_completions: u64,
    pub resets: u64,
    pub blocked_waits: u64,
    pub wakeups: u64,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct TraceEvent {
    pub time: u64,
    pub handle: u64,
    pub duration: u64,
    pub tag: u32,
    pub kind: u32,
    pub value: u32,
    pub queued: u32,
    pub device_id: u32,
    pub reserved: u32,
}
