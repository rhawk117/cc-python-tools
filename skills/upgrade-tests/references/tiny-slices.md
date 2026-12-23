# Writing tiny slices

Read this in step 6, before replacing the first `FILL IN`. `hypothetically` makes every test change with nothing but the brief and the repository's CLAUDE.md files, so what you write is its whole understanding of the task. Write the decision, not the goal.

## What a behavior holds

- **Rewrite as a property**: the property as an expression, the strategy for each argument, each case to pin with the name it pins, and the names of the tests that go.
- **Repair of a weak test**: the call, and the exact value or state to assert. Take the value from the documented rule, not from what the code returns today.
- **Repair of a brittle test**: the public function to call, the input, and what it must return. Name the private names and mocks that go.
- **Repair of a slow test**: what replaces the sleep, clock or network, by the parameter that takes it.
- **Round trip**: the domain of inputs the round trip holds for, and the strategy that generates exactly that domain.
- **State machine**: the model type, one rule per mutating method with what it does to the model, the bundles, and the invariant.

## Filled examples

```yaml
- name: rewrite-tests-unit-shop-test-codec-2
  agent: hypothetically
  files: [tests/unit/shop/test_codec.py]
  module: src/shop/codec.py
  tests: [tests/unit/shop/test_codec.py]
  behavior: >-
    Replace test_clamp_low, test_clamp_mid, test_clamp_high and test_clamp_mid_again
    with one property, test_clamp_keeps_quantity_in_range: for every integer
    quantity, 0 <= clamp_quantity(quantity) <= 99, and clamp_quantity(quantity) ==
    quantity whenever 0 <= quantity <= 99. Strategy: st.integers(). Pin
    @example(quantity=-5).via('below range'), @example(quantity=500).via('above range'),
    @example(quantity=99).via('upper bound').
  done_when: >-
    The property and its @example pins pass under uv run pytest, test-harness check
    reports nothing for this file, and the hand-written cases are gone.

- name: roundtrip-src-shop-codec-4
  agent: hypothetically
  files: [tests/unit/shop/test_codec_properties.py]
  module: src/shop/codec.py
  behavior: >-
    Add test_decode_undoes_encode: decode_order(encode_order(sku, quantity)) ==
    (sku, quantity). Strategies: sku is st.text(), quantity is st.integers().
    decode_order splits on the last colon, so a colon inside a sku round-trips too;
    pin @example(sku='a:b', quantity=1).via('colon inside the sku').
  done_when: >-
    The new property passes under uv run pytest and test-harness check reports
    nothing for this file.

- name: machine-src-shop-cart-3
  agent: hypothetically
  files: [tests/unit/test_cart_machine.py]
  module: src/shop/cart.py
  behavior: >-
    CartMachine drives Cart beside a model dict[str, int]. Bundle skus.
    add_item(sku from st.sampled_from(('a', 'b', 'c')), quantity from
    st.integers(1, 5)) adds quantity to model[sku] and targets skus; remove_item(sku
    consumed from skus) pops it from the model. Invariant: cart.items == model and
    cart.count_items() == sum(model.values()).
  done_when: >-
    The state machine passes, test-harness check reports nothing for its file, and
    the mutation run against the module reports no open survivors.
```

## Too big for one slice

- More than one property, or one property and a deletion elsewhere in the file: split it.
- A strategy or fixture that several slices use: put it in its own `pip-squeak` slice first, then name it under `reuse` in each slice that uses it.
- A rewrite whose claim you cannot state in two sentences: you have not found the property yet. Read more, or set the candidate aside.
- A machine with more than four rules: give it the four that change state most, and leave the rest for a second slice once the first passes.

## When a worker blocks

A worker blocks when the brief leaves a choice open. Answer the choice in `behavior` and dispatch the slice again. Do not reword the same behavior and hope.
