//! Device tree helpers.

use core::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use fdt::{Fdt, properties::Compatible};
use log::info;

static CLOCK_FREQ: AtomicUsize = AtomicUsize::new(0);
static QPU_PRESENT: AtomicBool = AtomicBool::new(false);

/// Initializes early device information from the flattened device tree.
pub(crate) fn init(dtb_pa: usize) {
    let fdt = unsafe { Fdt::from_ptr(dtb_pa as *const u32) }.expect("invalid device tree");
    let qpu_present = fdt
        .find_node("/soc/qpu@10009000")
        .and_then(|node| node.property::<Compatible>())
        .is_some_and(|compatible| compatible.compatible_with("rcore,course-qpu"));
    QPU_PRESENT.store(qpu_present, Ordering::Relaxed);
    let cpus = fdt.root().cpus();
    let clock_freq = cpus
        .common_timebase_frequency()
        .or_else(|| cpus.iter().next().map(|cpu| cpu.timebase_frequency()))
        .expect("missing timebase-frequency in device tree") as usize;
    CLOCK_FREQ.store(clock_freq, Ordering::Relaxed);
    info!("CLOCK_FREQ from device tree: {}", clock_freq);
}

pub(crate) fn qpu_present() -> bool {
    QPU_PRESENT.load(Ordering::Relaxed)
}

/// Returns the number of `mtime` ticks per second.
pub(crate) fn clock_freq() -> usize {
    let clock_freq = CLOCK_FREQ.load(Ordering::Relaxed);
    assert!(clock_freq != 0, "device tree is not initialized");
    clock_freq
}
