# Gate 3 - story / fuzzy matching report

- aligned items total: **4102** (duplicate-propagated: 59, shabad-coherence: 1234, ordered-gap: 124)
- fuzzy candidates: **14442**
- matchable items: **5783**

## Outcome distribution (matchable items)

| outcome | items |
|---|---|
| aligned_order/duplicate | 4102 |
| matched_partial | 636 |
| ambiguous | 368 |
| not_located | 334 |
| matched_full | 257 |
| not_located (no candidate) | 86 |

## Top-scoring fuzzy matches (sample)

- `V1.hymns.rag_sorath_ashtapadi.0106` score=1.0 Ang 662-662 Raag Dhanaasree / Guru Nanak Dev Ji / R4V ['A0662-037'] terms=['qazi', 'lie', 'tell', 'filth', 'eat']
  - MAC: 'The Qazi telleth lies and eateth filth.'
  - SGGS: 'The Qazi tells lies and eats filth;'
- `V1.japji.main.0323` score=0.9949 Ang 695-695 Raag Dhanaasree / Bhagat Sain Ji / LB4 ['A0695-021'] terms=['hail']
  - MAC: 'Hail! Hail to Him,'
  - SGGS: 'Hail to You, Lord, hail to You!'
- `V1.japji.main.0329` score=0.9949 Ang 695-695 Raag Dhanaasree / Bhagat Sain Ji / LB4 ['A0695-021'] terms=['hail']
  - MAC: 'Hail 1 Hail to Him,'
  - SGGS: 'Hail to You, Lord, hail to You!'
- `V1.japji.main.0335` score=0.9949 Ang 695-695 Raag Dhanaasree / Bhagat Sain Ji / LB4 ['A0695-021'] terms=['hail']
  - MAC: 'Hail ! Hail to Him,'
  - SGGS: 'Hail to You, Lord, hail to You!'
- `V1.life.ch04.0019` score=0.9943 Ang 1289-1289 Raag Malaar / Guru Nanak Dev Ji / SYP ['A1289-035'] terms=['flesh', 'mouth', 'tongue', 'breath']
  - MAC: 'His mouth is of flesh, his tongue is of flesh, his breath is in flesh.'
  - SGGS: 'His mouth is flesh, his tongue is flesh; his breath is in the flesh.'
- `V1.life.ch09.0149` score=0.9863 Ang 417-417 Raag Aasaa / Guru Nanak Dev Ji / UK6 ['A0417-021'] terms=['square', 'frontal', 'hindu', 'women', 'mark']
  - MAC: 'How shall Hindu women now bathe and apply frontal marks without their sacred squares ?'
  - SGGS: 'Without their sacred squares, how shall the Hindu women bathe and apply the frontal marks to their foreheads?'
- `V1.life.ch09.0237` score=0.986 Ang 548-548 Raag Bihaagraa / Guru Ramdas Ji / 5X4 ['A0548-030'] terms=['belong', 'create']
  - MAC: 'Creator, Thou belongest to all.'
  - SGGS: 'All are Yours, and You belong to all. You created all.'
- `V1.life.ch09.0079` score=0.9793 Ang 725-725 Raag Tilang / Guru Nanak Dev Ji / B6R ['A0725-001'] terms=['laid', 'garden', 'act', 'out', 'know']
  - MAC: 'He Himself who hath laid out its garden knoweth and acteth.'
  - SGGS: 'He Himself knows, and He Himself acts; He laid out the garden of the world. ||1||'
- `V1.life.ch09.0067` score=0.979 Ang 266-266 Raag Gauree / Guru Arjan Dev Ji / N8F ['A0266-057'] terms=['preserv', 'womb', 'fire']
  - MAC: 'Who preserved us in the fire of the womb ;'
  - SGGS: 'in the fire of the womb, He preserved you.'
- `V1.life.ch14.0026` score=0.9774 Ang 1035-1035 Raag Maaroo / Guru Nanak Dev Ji / 7MZ ['A1035-027'] terms=['going', 'com', 'destroy', 'create']
  - MAC: 'Neither creation nor destruction, nor coming nor going.'
  - SGGS: 'There was no creation or destruction, no coming or going.'
- `V1.life.ch13.0034` score=0.9723 Ang 147-147 Raag Maajh / Guru Nanak Dev Ji / DPC ['A0147-009'] terms=['great', 'accord', 'bestow', 'gift', 'lord']
  - MAC: 'As great as the Lord is, so great are His gifts ; He bestoweth according to His pleasure.'
  - SGGS: 'As Great as our Lord and Master is, so great are His gifts. He bestows them according to His Will.'
- `V1.life.ch09.0135` score=0.9691 Ang 417-417 Raag Aasaa / Guru Nanak Dev Ji / UK6 ['A0417-006'] terms=['hail', 'father']
  - MAC: 'Hail, Father ! hail !'
  - SGGS: 'Hail to You, O Father Lord, Hail to You!'
- `V1.life.ch09.0046` score=0.9673 Ang 462-462 Raag Aasaa / Guru Nanak Dev Ji / GK0 ['A0462-026'] terms=['hundr', 'time', 'sacrifice', 'day', 'guru']
  - MAC: 'I am a sacrifice, Nanak, to my Guru a hundred times a day,'
  - SGGS: 'A hundred times a day, I am a sacrifice to my Guru;'
- `V1.life.ch02.0056` score=0.9659 Ang 1232-1232 Raag Saarang / Guru Nanak Dev Ji / 7PA ['A1232-008'] terms=['live', 'mother', 'how']
  - MAC: 'Without the Name how could I live, O mother ?'
  - SGGS: 'How can I live, O my mother?'
- `V1.life.ch03.0087` score=0.9618 Ang 141-141 Raag Maajh / Guru Nanak Dev Ji / EB4 ['A0141-008'] terms=['prayer', 'five', 'time', 'name']
  - MAC: 'There are iive prayers, five times foi prayer, and five names for them —'
  - SGGS: 'There are five prayers and five times of day for prayer; the five have five names.'

## Fixture checks

All fixture checks passed.
