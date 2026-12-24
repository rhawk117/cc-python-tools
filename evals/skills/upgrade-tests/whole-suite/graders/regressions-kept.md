---
type: regex
pattern: '^(?=[\s\S]*test_no_discount_keeps_the_price\S* PASSED)(?=[\s\S]*test_issue_41_removing_the_last_unit_drops_the_sku\S* PASSED)(?=[\s\S]*test_a_sku_may_hold_a_colon\S* PASSED)'
target: {source: file, path: pytest.txt}
---
