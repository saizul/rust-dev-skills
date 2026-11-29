//! Calculator.
//!
//! ```
//! assert_eq!(calc::add(2, 2), 4);
//! ```

/// Adds two numbers.
///
/// ```
/// assert_eq!(calc::add(1, 2), 3);
/// ```
///
/// ```text
/// not a test
/// ```
///
/// ```ignore
/// also not run
/// ```
pub fn add(a: i64, b: i64) -> i64 {
    a + b
}

pub fn div(a: i64, b: i64) -> i64 {
    if b == 0 {
        panic!("division by zero");
    }
    a / b
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    #[test]
    fn adds() {
        assert_eq!(add(2, 3), 5);
    }

    #[test]
    #[should_panic]
    fn div_zero() {
        div(1, 0);
    }

    #[test]
    #[ignore]
    fn slow() {
        std::thread::sleep(std::time::Duration::from_secs(1));
    }

    proptest! {
        #[test]
        fn add_commutes(a in -1000i64..1000, b in -1000i64..1000) {
            prop_assert_eq!(add(a, b), add(b, a));
        }
    }
}
