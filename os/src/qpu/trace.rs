use super::{now, mmio};
use crate::qpu_abi::{END, TraceEvent};
use crate::task::ProcessControlBlock;
use alloc::{collections::VecDeque, sync::{Arc, Weak}};

const TRACE_CAPACITY: usize = 8192;

pub struct Trace {
    owner: Weak<ProcessControlBlock>,
    events: VecDeque<TraceEvent>,
    start_busy: u64,
    lost: u32,
    end: Option<TraceEvent>,
}

impl Trace {
    pub fn new(owner: &Arc<ProcessControlBlock>) -> Self {
        Self {
            owner: Arc::downgrade(owner),
            events: VecDeque::with_capacity(TRACE_CAPACITY),
            start_busy: mmio::busy_cycles(),
            lost: 0,
            end: None,
        }
    }

    pub fn owned_by(&self, owner: &Arc<ProcessControlBlock>) -> bool {
        self.owner.as_ptr() == Arc::as_ptr(owner)
    }

    pub fn push(&mut self, event: TraceEvent) {
        if self.end.is_some() {
            return;
        }
        if self.events.len() < TRACE_CAPACITY {
            self.events.push_back(event);
        } else {
            self.lost = self.lost.saturating_add(1);
        }
    }

    pub fn stop(&mut self) {
        if self.end.is_none() {
            self.end = Some(TraceEvent {
                time: now(),
                duration: mmio::busy_cycles().wrapping_sub(self.start_busy),
                kind: END,
                value: self.lost,
                ..TraceEvent::default()
            });
        }
    }

    pub fn peek(&self) -> Option<TraceEvent> {
        self.events.front().copied().or(self.end)
    }

    pub fn pop(&mut self) {
        self.events.pop_front();
    }
}
