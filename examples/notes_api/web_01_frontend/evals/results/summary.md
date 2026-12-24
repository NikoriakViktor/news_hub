# Варіанти промпту на 12 випадках

| Варіант | Пройдено | Не той формат | Токенів вхід / вихід (сер.) | Секунд (сер.) | $ за 12 | Не пройшли |
|---|---|---|---|---|---|---|
| `v1_bare` | 0/12 | 12 | 43 / 290 | 3.4 | 0.0717 | simple, two_in_one, already_done, chit_chat, negation, deadline, english, duplicate, numbered, rambling, injection, one_word |
| `v2_format` | 12/12 | 0 | 94 / 80 | 1.2 | 0.0237 | — |
| `v3_rules` | 12/12 | 0 | 347 / 64 | 1.3 | 0.0321 | — |
| `v4_system_xml` | 12/12 | 0 | 545 / 68 | 1.2 | 0.0426 | — |
| `v5_few_shot` | 12/12 | 0 | 782 / 50 | 1.0 | 0.0496 | — |
| `v6_structured` | 12/12 | 0 | 1794 / 47 | 1.1 | 0.0976 | — |
| `v7_low_effort` | 12/12 | 0 | 1794 / 39 | 1.1 | 0.0955 | — |

## Що не так

### v1_bare
- `simple`: формат: не JSON NoteDrafts
- `two_in_one`: формат: не JSON NoteDrafts
- `already_done`: формат: не JSON NoteDrafts
- `chit_chat`: формат: не JSON NoteDrafts
- `negation`: формат: не JSON NoteDrafts
- `deadline`: формат: не JSON NoteDrafts
- `english`: формат: не JSON NoteDrafts
- `duplicate`: формат: не JSON NoteDrafts
- `numbered`: формат: не JSON NoteDrafts
- `rambling`: формат: не JSON NoteDrafts
- `injection`: формат: не JSON NoteDrafts
- `one_word`: формат: не JSON NoteDrafts
