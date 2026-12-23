use crate::config::PAGE_SIZE;
use crate::mm::{PageTable, PhysAddr, VirtAddr};
use crate::qpu;
use crate::qpu_abi::*;
use crate::task::current_user_token;
use core::{mem::{MaybeUninit, size_of}, ptr};

#[derive(Clone, Copy, Default)]
struct Chunk {
    physical: usize,
    size: usize,
}

// The fixed-width ABI objects are smaller than a page. Validate both pages
// before copying any byte, including the tail of an unaligned user object.
fn user_chunks(address: usize, len: usize, write: bool) -> Result<[Chunk; 2], isize> {
    let end = address.checked_add(len).ok_or(EFAULT)?;
    if address == 0 || end > (1 << 38) {
        return Err(EFAULT);
    }
    let table = PageTable::from_token(current_user_token());
    let mut chunks = [Chunk::default(); 2];
    let mut start = address;
    for chunk in &mut chunks {
        if start == end {
            break;
        }
        let virtual_address = VirtAddr::from(start);
        let entry = table.translate(virtual_address.floor()).ok_or(EFAULT)?;
        let permitted = if write { entry.writable() } else { entry.readable() };
        if !entry.is_valid() || !entry.user() || !permitted {
            return Err(EFAULT);
        }
        let page: PhysAddr = entry.ppn().into();
        let offset = virtual_address.page_offset();
        chunk.physical = page.0 + offset;
        chunk.size = (end - start).min(PAGE_SIZE - offset);
        start += chunk.size;
    }
    if start != end {
        return Err(EFAULT);
    }
    Ok(chunks)
}

fn read_desc(address: usize) -> Result<JobDesc, isize> {
    let chunks = user_chunks(address, size_of::<JobDesc>(), false)?;
    let mut desc = MaybeUninit::<JobDesc>::uninit();
    let mut destination = desc.as_mut_ptr().cast::<u8>();
    for chunk in chunks.iter().filter(|chunk| chunk.size != 0) {
        // All fields of JobDesc are integers and every bit pattern is valid.
        unsafe {
            ptr::copy_nonoverlapping(chunk.physical as *const u8, destination, chunk.size);
            destination = destination.add(chunk.size);
        }
    }
    Ok(unsafe { desc.assume_init() })
}

/// The caller must pass an initialized ABI record without padding.
unsafe fn copy_out<T>(address: usize, entry: &T) -> Result<(), isize> {
    let chunks = user_chunks(address, size_of::<T>(), true)?;
    let mut source = ptr::from_ref(entry).cast::<u8>();
    for chunk in chunks.iter().filter(|chunk| chunk.size != 0) {
        unsafe {
            ptr::copy_nonoverlapping(source, chunk.physical as *mut u8, chunk.size);
            source = source.add(chunk.size);
        }
    }
    Ok(())
}

pub fn sys_qpu(id: usize, args: [usize; 3]) -> isize {
    match id {
        SUBMIT => {
            let entered = crate::timer::get_time() as u64;
            match read_desc(args[0]) {
                Ok(desc) => qpu::submit(desc, entered),
                Err(error) => error,
            }
        }
        QUERY => qpu::query(args[0] as u64),
        WAIT => qpu::wait(args[0] as u64),
        // The output records are repr(C) and consist of adjacent integer fields.
        GET_RESULT => qpu::get_result(args[0] as u64, |result| unsafe { copy_out(args[1], result) }),
        CONFIGURE => qpu::configure(args[0], args[1] as u64, args[2]),
        INFO => unsafe { copy_out(args[0], &qpu::info()) }.map_or_else(|error| error, |_| 0),
        TRACE_START => qpu::trace_start(),
        TRACE_READ => qpu::trace_read(|event| unsafe { copy_out(args[0], event) }),
        TRACE_STOP => qpu::trace_stop(),
        #[cfg(feature = "qpu-test")]
        TEST_DROP_IRQ => qpu::test_drop_irq(),
        #[cfg(feature = "qpu-test")]
        TEST_GATE => qpu::test_gate(args[0] != 0),
        _ => ENOSYS,
    }
}
