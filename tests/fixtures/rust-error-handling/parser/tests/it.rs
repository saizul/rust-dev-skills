#[test]
fn integration() {
    let m = parser::parse("port = 80").unwrap();
    assert_eq!(parser::port(&m).unwrap(), 80);
}
