# Plasma Deck

- **Effect:** Balance Chips and Mult when calculating score for played hand; X2 base Blind size
- **Unlock:** Win a run with any deck on the Blue Stake difficulty or harder

The Plasma Deck is an unlockable deck that changes the way score is calculated in exchange for higher base Blind sizes. It is unlocked by winning a run with any deck on Blue Stake or higher.

For example, a Level 1 flush (10,8,7,6,4), would normally be calculated as

- 70 × 4 = 280

However, with the Plasma deck, the total Chips and total Mult are averaged together (or balanced) before they get multiplied.

1. 70 + 4 = 74
1. 74 / 2 = 37
1. 37 × 37 = 1,369

In fact, the hand score will almost always be higher after balancing (see Mathematical Proofs).

## Starting Contents

It contains the 52 cards of a normal deck: four suits, each with 13 cards (2 to 10, Jack, Queen, King and Ace).

## Mathematical Proofs

### Proof that balancing (almost) always increases a hand's score

This is a case of the AM–GM inequality. Let Chips be C and Mult be M . The balanced hand score is given by ((C+M)/(2))^2 , and the normal hand score is given as CM .

Balanced Hand Score = ((C+M)/(2))^2, ; = (C^2+M^2+2CM)/(4), ; = (C^2+M^2-2CM+4CM)/(4), ; = (C^2+M^2-2CM)/(4)+(4CM)/(4), ; = (C^2+M^2-2CM)/(4) + CM.

Balanced Hand Score = ((C-M)^2)/(4) + Normal Hand Score.

Therefore, the balanced hand score will always be greater than or equal to the normal hand score. They will only be equal if C=M , indicating the normal hand score was already balanced. This inequality is expressed as

((C+M)/(2))^2 ≥ CM

which is a form of the AM-GM inequality.

However, this assumes no rounding. In reality, balancing rounds half-down, which can in some cases actually reduce the final score. For example, if Chips and Mult differ by exactly 1:

Before balancing, score = CM = n(n+1) = n^2 + n .

After balancing, score = floor((2n+1)/(2))^2 = n^2 , which is less than n^2 + n .

### Plasma Deck requires a 5.8x ratio between Chips and Mult to be as effective as other decks

Due to Plasma Deck's doubled Blind size, some hands are less effective at beating a large Blind when played on Plasma Deck. A hand's effectiveness can be measured as its score divided by the Blind size—like the Blind has an HP bar and a hand reduces it by a percentage.

Specifically, a hand's Mult has to be around 5.8x its Chips, or its Chips around 5.8x its Mult, for the hand to be as effective on Plasma Deck as on a normal-scoring deck. What follows is a proof:

Let Chips be C and Mult be M . The normal hand score is given as CM , while the balanced hand score is given as ((C+M)/(2))^2 . The effectiveness of a given hand is measured as its score divided by the Blind size S . On a normal-scoring deck, this is measured as (CM)/(S) ; on Plasma Deck, it is measured as ((C+M)^2)/(8S) where the doubled Blind size 2S is accounted for. To find the Chips–Mult ratio (C)/(M) where a hand becomes equally effective on both decks, set the two measures equal:

(CM)/(S) = ((C+M)^2)/(8S), ; 8CM = (C+M)^2, ; 8CM = C^2 + M^2 + 2CM,; 0 = C^2 + M^2 - 6CM.

Solve for C using the quadratic formula, treating M as a constant:

C = (6M ± sqrt((-6M)^2 - 4M^2))/(2), ; = (6M ± sqrt(36M^2 - 4M^2))/(2), ; = (6M ± sqrt(32M^2))/(2), ; = (6M ± 4sqrt(2)M)/(2), ; = 3M ± 2sqrt(2)M.

The two solutions are approximately

C ≈ 5.828M and C ≈ 0.172M.

These solutions are reciprocals of each other, which means either (C)/(M ≈ 5.828) , or (M)/(C) ≈ 5.828 .
