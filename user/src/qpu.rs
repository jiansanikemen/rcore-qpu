//! User-facing API for the course QPU. Errors are negative ABI errno values.

pub use crate::qpu_abi::*;

pub type JobHandle = u64;

fn call(id: usize, args: [usize; 3]) -> Result<usize, isize> {
    let status = crate::syscall::syscall(id, args);
    if status < 0 { Err(status) } else { Ok(status as usize) }
}

pub fn qpu_submit(desc: &JobDesc) -> Result<JobHandle, isize> {
    call(SUBMIT, [core::ptr::from_ref(desc) as usize, 0, 0]).map(|id| id as u64)
}

pub fn qpu_query(handle: JobHandle) -> Result<u32, isize> {
    call(QUERY, [handle as usize, 0, 0]).map(|state| state as u32)
}

pub fn qpu_wait(handle: JobHandle) -> Result<u32, isize> {
    call(WAIT, [handle as usize, 0, 0]).map(|state| state as u32)
}

pub fn qpu_get_result(handle: JobHandle) -> Result<JobResult, isize> {
    let mut result = JobResult::default();
    call(GET_RESULT, [handle as usize, core::ptr::from_mut(&mut result) as usize, 0])?;
    Ok(result)
}

pub fn qpu_configure(policy: u32, threshold: u64, capacity: usize) -> Result<(), isize> {
    call(CONFIGURE, [policy as usize, threshold as usize, capacity]).map(|_| ())
}

pub fn qpu_info() -> Result<DeviceInfo, isize> {
    let mut info = DeviceInfo::default();
    call(INFO, [core::ptr::from_mut(&mut info) as usize, 0, 0])?;
    Ok(info)
}

pub fn qpu_trace_start() -> Result<(), isize> {
    call(TRACE_START, [0; 3]).map(|_| ())
}

pub fn qpu_trace_read() -> Result<Option<TraceEvent>, isize> {
    let mut event = TraceEvent::default();
    let count = call(TRACE_READ, [core::ptr::from_mut(&mut event) as usize, 0, 0])?;
    Ok((count != 0).then_some(event))
}

pub fn qpu_trace_stop() -> Result<(), isize> {
    call(TRACE_STOP, [0; 3]).map(|_| ())
}

pub fn qpu_test_drop_irq() -> Result<(), isize> {
    call(TEST_DROP_IRQ, [0; 3]).map(|_| ())
}

pub fn qpu_test_gate(hold: bool) -> Result<(), isize> {
    call(TEST_GATE, [usize::from(hold), 0, 0]).map(|_| ())
}
