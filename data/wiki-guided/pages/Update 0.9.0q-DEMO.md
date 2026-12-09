# Update 0.9.0q-DEMO

### Changes

- View undrawn cards in deck
- Peek undrawn cards in deck
- Increased base score for Flush and Straight
- Increased planet bonus per level for Flush and Straight (Saturn and Jupiter)
- Can now sell cards in more situations
- Changed Negative effect to be slightly hue shifted
- New run screen in main menu defaults to 'Continue' when applicable
- reworded Death to be more clear
- Bosses that debuff your entire hand and throw it away warn you when they are about to do so
- Brand new tooltip system, more information is now displayed for cards
- Renamed high scores to stats
- New top 10 stats screen for each most used Joker/Consumable/Voucher
- Seeded runs can no longer discover items in your collection
- Seeded runs no longer count toward your stats
- Seeded runs no longer allow you to unlock items in your collection
- View Deck button only shows on hover
- Changed Blackboard to count debuffed Spades/Clubs but NOT debuffed Wild cards
- Changed wording on Dusk to say 'Retrigger'
- Changed To Do List to always randomly select a different poker hand
- Changed the Deck Peek to have larger labels/shade coded columns for Aces/Faces/Numbers
- Updated wording on Smeared Joker to be more explicit
- Removed texture scaling options (set to on/off)

### Bugfixes

- Fixed a bug where collection alerts were staying on screen after closing the collection menu
- Fixed a bug where viewing poker hands was creating garbage in engine
- Fixed a bug where using consumables when round ends crashes game
- Fixed a bug where non-integer numbers were being shown for display resolution
  - Make Balatro run in high DPI mode to fix this, but otherwise there isn't an issue with the numbers being off
- Fixed a bug where To Do List had hand reroll on reload
- Fixed a bug where packs were respawning on load after rerolling in the shop
- Fixed a bug where cards were not correctly being pseudorandomly selected by things like The Wheel of Fortune, Aura, Talisman, etc.
- Fixed a bug where double clicking 'play' on The Psychic caused wacky things
- Fixed a bug where Glass cards with Gold Seals get redrawn to hand as nothing
- Fixed a bug where empty decks could not be clicked
- Fixed a bug where DNA created cards with a red back instead of the deck colour
- Fixed typos
- Fixed a bug where starting new run while current run in progress did not reset win streak
- Fixed a bug where seeded runs contributed to win streak/losing streak
- Fixed a bug where To Do List seed was being messed up by Collection Joker
- Fixed bug where To Do List was rerolling to same poker hand
- Fixed a bug on controller where multiple hands could be played at once
