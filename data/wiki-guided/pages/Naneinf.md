# Naneinf

Naneinf is the score displayed when a player achieves a score greater than ~1.80e308. Similarly, the target score for Ante 39 is "nan", since 4.8e309 overflows to Naneinf.

'nan' means Not a Number, 'e' is the scientific notation for the exponent, specifically where the game is multiplying a number by 10 raised to a power, and 'inf' is an abbreviation for Infinity.

This is why Mr. Bones does not prevent death on Ante 39: the player's score is compared to 25% of nan, which is nan, and therefore it is determined the player did not score enough to be saved by Mr. Bones. These limitations make it impossible to progress past Ante 39. LocalThunk has stated that while it was "an accident", he does not intend to fix it, considering it "iconic".

## Mathematics

Balatro is programmed in Lua which uses the IEEE-754 standard for double-precision floating-point format to store numbers. Because of the limited range of possible values, numbers over ~1.80 × 10^308 are represented as infinity which, in text form, is written as “inf”.

The largest representable number in this format is 2^(1024)×(1-2^(-53)) which can be rewritten as 2^(1024)-2^(971) . This is approximately equal to 1.80 × 10^308.

Balatro's scientific notation uses an exponent and a mantissa. Lua's built-in method for logarithms defines (∞)=∞ . This result is the exponent and gets rounded down to a whole number, which is insignificant for infinity.

The mantissa is obtained by dividing the original score by 10^exponent. (∞)/(10^(∞)) simplifies to (∞)/(∞) which is an indeterminate form. Lua defines this case to yield Not a Number, also known as NaN. In text, Lua represents an invalid number as “nan”.

These strings — “nan” and “inf” — are displayed with the “e” notation in the middle to get “naneinf” as the score counter. Because this is only how your score is displayed, it still behaves as expected for positive infinity; a hand score of "naneinf" beats any valid target score.

All mathematical comparisons return false when comparing to nan in Lua.

## Methods

- Creating many Negative copies of Cryptid with Perkeo, and using them to surpass the typical hand size limit.
- Using Burglar, The Serpent and many copy effects on Plasma Deck, which under particular circumstances, is just barely enough to reach naneinf.
- Creating many Negative copies of Ectoplasm and Ankh with Perkeo to repeatedly clone an Eternal joker, such as Eternal.
- Exploiting one of the bugs that increases hand size.
