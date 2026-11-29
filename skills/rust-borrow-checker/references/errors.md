# Borrow-checker errors and fixes

Each section: what the compiler means, a minimal failing example, fixes in order of
preference. Run `rustc --explain CODE` for the official text.

## E0382 use of moved value

```rust
let name = String::from("ada");
let user = User { name };        // moved here
println!("{name}");              // used after move
```

Fixes: use the value before moving it; borrow instead of moving (`fn greet(name: &str)`);
`name.clone()` if it is cheap or rare; for loops, iterate by reference
(`for x in &items`) instead of `for x in items`. Small plain data can `#[derive(Clone, Copy)]`.

## E0499 two mutable borrows

```rust
let a = &mut v[0];
let b = &mut v[1];               // second &mut v while a is alive
std::mem::swap(a, b);
```

Fixes: `v.swap(0, 1)`; `let (left, right) = v.split_at_mut(1);`; borrow different
struct fields separately (`let (x, y) = (&mut s.x, &mut s.y);` works, calling two
`&mut self` methods does not); finish with the first borrow before taking the second.

## E0502 mutable borrow while immutably borrowed

```rust
let first = &v[0];
v.push(4);                       // may reallocate: first would dangle
println!("{first}");
```

Fixes: copy the value out (`let first = v[0];`) or clone it; move the read after the
write; collect what you need first (`let ids: Vec<_> = map.keys().copied().collect();`
then mutate). For `self` methods: take the needed fields out before calling `&mut self`.

## E0505 move out while borrowed

```rust
let r = &s;
drop(s);                         // s moved while r is alive
println!("{r}");
```

Fixes: stop using the reference before the move; clone before moving.

## E0506 assign to borrowed value

Same shape as E0505 with an assignment. End the borrow first.

## E0507 cannot move out of a borrow

```rust
fn name(user: &User) -> String { user.name }        // moves out of &User
let first = vec_of_strings[0];                       // moves out of index
```

Fixes: return a reference (`&user.name` / `&str`); `.clone()`; `std::mem::take(&mut x.name)`
(needs `&mut`, leaves the default); `Option::take()`; match by reference
(`match &self.state { State::A(s) => ... }`). Iterators: `.iter().cloned()` or `.into_iter()`
on an owned collection.

## E0515 returns a reference to data owned by the function

```rust
fn make() -> &str { let s = String::from("x"); &s }
```

Fixes: return `String`; or take a buffer parameter (`fn fill(out: &mut String)`);
or return `Cow<'a, str>` when you sometimes borrow from an input.

## E0597 borrowed value does not live long enough

```rust
let r;
{
    let x = 5;
    r = &x;                      // x dropped at the end of the block
}
println!("{r}");
```

Fixes: declare the value in the outer scope; own the data in the struct instead of
borrowing (`String` instead of `&str` fields); for threads use `std::thread::scope`.

## E0716 temporary value dropped while borrowed

```rust
let parts: Vec<&str> = get_line().trim().split(',').collect();  // String temp dropped
```

Fix: bind the temporary first: `let line = get_line(); let parts: Vec<&str> = line.trim().split(',').collect();`

## E0373 closure may outlive the current function

```rust
let data = vec![1, 2, 3];
std::thread::spawn(|| println!("{data:?}"));   // borrows data
```

Fixes: `move ||` (and clone/Arc before if you still need it); `std::thread::scope(|s| s.spawn(|| ...))`
to borrow safely; for tokio tasks use `move` with `Arc`.

## E0106 missing lifetime specifier

```rust
fn longest(a: &str, b: &str) -> &str { if a.len() > b.len() { a } else { b } }
struct Parser { input: &str }
```

Fixes: `fn longest<'a>(a: &'a str, b: &'a str) -> &'a str`; for structs either add a
lifetime (`struct Parser<'a> { input: &'a str }`) or own the data (`String`). Elision
rules: one input reference -> the output gets its lifetime; `&self` methods -> output
gets `self`'s lifetime.

## "lifetime may not live long enough" (no code)

Usually a trait object or closure that needs `'static` (`Box<dyn Fn()>` defaults to
`+ 'static`), or a method returning a borrow of `self` with the wrong lifetime.
Fixes: add `+ 'a` to the trait object (`Box<dyn Fn() + 'a>`), move owned data into
the closure, or tie the output to `&self` instead of another parameter.

## E0596 cannot borrow as mutable

Declare `let mut`, take `&mut self` / `&mut T`, or (shared data) use `Cell`, `RefCell`,
`Mutex`, atomics.

## E0384 cannot assign twice to immutable variable

`let mut x`, or shadow: `let x = x + 1;`.

## Conditional borrow returned from a function (NLL problem case 3)

```rust
fn get_or_insert(map: &mut HashMap<u32, String>, k: u32) -> &String {
    if let Some(v) = map.get(&k) { return v; }   // borrow extends to the end
    map.insert(k, String::new());
    &map[&k]
}
```

Fix: `map.entry(k).or_default()`, or check with `contains_key` first and then `get`.
Polonius (the next borrow checker) accepts the original; stable does not yet.

## Smells that a design change is needed

- `Rc<RefCell<T>>` everywhere: consider an arena / `Vec<T>` with indices (`usize` ids).
- Lifetimes on every struct: the struct probably wants to own its data.
- `.clone()` in a hot loop to satisfy the checker: restructure the loop (two passes,
  indices, `split_at_mut`).
