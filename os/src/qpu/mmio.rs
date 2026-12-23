//! Register operations for the one-slot QPU on virt.

use crate::board::QPU_BASE;
use core::arch::asm;

pub const IDLE: u32 = 0;
pub const DONE: u32 = 2;
pub const ERROR: u32 = 3;

const VERSION: usize = 0x00;
const STATUS: usize = 0x04;
const CONTROL: usize = 0x08;
const JOB_ID: usize = 0x0c;
const EXEC_TICKS: usize = 0x10;
const SEED: usize = 0x14;
const RESULT: usize = 0x18;
const IRQ_STATUS: usize = 0x1c;
const ERROR_CODE: usize = 0x20;
const IRQ_ENABLE: usize = 0x24;
const BUSY_CYCLES_LO: usize = 0x28;
const BUSY_CYCLES_HI: usize = 0x2c;
const START: u32 = 1;
const ACK: u32 = 2;
const RESET: u32 = 4;

pub fn fence() {
    unsafe { asm!("fence iorw, iorw", options(nostack)) }
}

fn read(offset: usize) -> u32 {
    unsafe { ((QPU_BASE + offset) as *const u32).read_volatile() }
}

fn write(offset: usize, value: u32) {
    unsafe { ((QPU_BASE + offset) as *mut u32).write_volatile(value) }
}

pub fn version() -> u32 {
    read(VERSION)
}

pub fn status() -> u32 {
    read(STATUS)
}

pub fn pending() -> bool {
    read(IRQ_STATUS) & 1 != 0
}

pub fn irq_enable(enabled: bool) {
    write(IRQ_ENABLE, u32::from(enabled));
    fence();
}

pub fn reset() -> bool {
    irq_enable(false);
    write(CONTROL, RESET);
    fence();
    let idle = status() == IDLE && !pending();
    irq_enable(idle);
    idle
}

pub fn start(id: u32, ticks: u32, seed: u32) {
    write(JOB_ID, id);
    write(EXEC_TICKS, ticks);
    write(SEED, seed);
    fence();
    write(CONTROL, START);
    fence();
}

pub struct Terminal {
    pub status: u32,
    pub id: u32,
    pub result: u32,
    pub error: u32,
}

pub fn acknowledge(status: u32) -> Terminal {
    fence();
    let terminal = Terminal {
        status,
        id: read(JOB_ID),
        result: read(RESULT),
        error: read(ERROR_CODE),
    };
    fence();
    write(CONTROL, ACK);
    fence();
    terminal
}

pub fn busy_cycles() -> u64 {
    loop {
        let hi = read(BUSY_CYCLES_HI);
        fence();
        let lo = read(BUSY_CYCLES_LO);
        fence();
        if hi == read(BUSY_CYCLES_HI) {
            return (u64::from(hi) << 32) | u64::from(lo);
        }
    }
}
