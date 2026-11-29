#![deny(unsafe_op_in_unsafe_fn)]
//! Fixed-capacity ring buffer with some deliberately unreviewed unsafe code.
use std::mem::MaybeUninit;

pub struct Ring<T> {
    buf: Vec<MaybeUninit<T>>,
    head: usize,
    len: usize,
    ptr: *mut T,
}

static mut COUNTER: usize = 0;

unsafe impl<T: Send> Send for Ring<T> {}

impl<T> Ring<T> {
    pub fn with_capacity(cap: usize) -> Self {
        let mut buf = Vec::with_capacity(cap);
        unsafe { buf.set_len(cap) };
        Ring { buf, head: 0, len: 0, ptr: std::ptr::null_mut() }
    }

    pub fn get(&self, i: usize) -> Option<&T> {
        if i >= self.len {
            return None;
        }
        let idx = (self.head + i) % self.buf.len();
        // SAFETY: idx < buf.len() and slots in [head, head+len) are initialised.
        Some(unsafe { self.buf.get_unchecked(idx).assume_init_ref() })
    }

    /// Returns the raw slot.
    pub unsafe fn slot(&self, i: usize) -> *const T {
        // SAFETY: caller guarantees i < capacity.
        unsafe { self.buf.as_ptr().add(i) as *const T }
    }

    /// Reads a slot without checks.
    ///
    /// # Safety
    /// `i` must be < len and the slot must be initialised.
    pub unsafe fn read_unchecked(&self, i: usize) -> T {
        // SAFETY: guaranteed by the caller, see # Safety.
        unsafe { std::ptr::read(self.buf.as_ptr().add(i) as *const T) }
    }

    pub fn as_bytes(&self) -> &[u8] {
        unsafe { std::slice::from_raw_parts(self.ptr as *const u8, self.len) }
    }

    pub fn poke(&self, v: &T) {
        let p = v as *const T as *mut T;
        let _ = p;
        unsafe {
            COUNTER += 1;
        }
    }
}

pub fn bits(x: f32) -> u32 {
    // the string "unsafe {" in a comment is ignored
    let msg = "unsafe { not code }";
    let _ = msg;
    unsafe { std::mem::transmute::<f32, u32>(x) }
}
