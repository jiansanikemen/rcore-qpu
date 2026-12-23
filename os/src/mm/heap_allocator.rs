use crate::config::KERNEL_HEAP_SIZE;
use crate::sync::UPIntrFreeCell;
use buddy_system_allocator::Heap;
use core::alloc::{GlobalAlloc, Layout};
use core::ptr::{self, NonNull, addr_of_mut};

struct KernelAllocator(UPIntrFreeCell<Heap>);

unsafe impl GlobalAlloc for KernelAllocator {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        self.0.exclusive_session(|heap| {
            heap.alloc(layout).map_or(ptr::null_mut(), NonNull::as_ptr)
        })
    }

    unsafe fn dealloc(&self, address: *mut u8, layout: Layout) {
        self.0.exclusive_session(|heap| {
            heap.dealloc(unsafe { NonNull::new_unchecked(address) }, layout);
        });
    }
}

// An IRQ can enqueue a runnable thread while interrupting a kernel allocation.
#[global_allocator]
static HEAP_ALLOCATOR: KernelAllocator =
    KernelAllocator(unsafe { UPIntrFreeCell::new(Heap::empty()) });

static mut HEAP_SPACE: [u8; KERNEL_HEAP_SIZE] = [0; KERNEL_HEAP_SIZE];

pub fn init_heap() {
    HEAP_ALLOCATOR.0.exclusive_session(|heap| unsafe {
        heap.init(addr_of_mut!(HEAP_SPACE) as usize, KERNEL_HEAP_SIZE);
    });
}

#[allow(unused)]
pub fn heap_test() {
    use alloc::boxed::Box;
    use alloc::vec::Vec;
    unsafe extern "C" {
        safe fn sbss();
        safe fn ebss();
    }
    let bss_range = linker_symbol_addr!(sbss)..linker_symbol_addr!(ebss);
    let a = Box::new(5);
    assert_eq!(*a, 5);
    assert!(bss_range.contains(&(a.as_ref() as *const _ as usize)));
    drop(a);
    let mut v: Vec<usize> = Vec::new();
    for i in 0..500 {
        v.push(i);
    }
    for (i, val) in v.iter().take(500).enumerate() {
        assert_eq!(*val, i);
    }
    assert!(bss_range.contains(&(v.as_ptr() as usize)));
    drop(v);
    println!("heap_test passed!");
}
