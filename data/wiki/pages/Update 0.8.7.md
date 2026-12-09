# Update 0.8.7

### Changes

- Added 'Tags' - rewards for skipping each blind
- 15 new tags in total:
  - Uncommon Tag, Rare Tag, Negative Tag, Foil Tag, Holographic Tag, Polychrome Tag, Investment Tag, Voucher Tag, Boss Tag, Gold Seal Tag, Charm Tag, Meteor Tag, Enhanced Tag, Handy Tag, Garbage Tag
- Tags are automatically used at the appropriate time
- Blinds are now encountered individually.
- Vouchers no longer restock every round. Defeating the boss blind restocks the shop voucher
- Unpurchased vouchers will reappear in the next shop until the boss blind is defeated
- Tutorial updated with this information
- Added tooltip text to The High Priestess to show which card it will copy
- Added a 'copy seed' button to the game, copies seed to clipboard
- Added 'paste seed' button to new seeded runs, pastes text from clipboard
- Removed the Silver Spoon/Heirloom vouchers
- Added Blank/[????] vouchers to replace them
- Modified some Joker text to be more consistent
- Invisible Joker now self destructs when it pays out
- Right click now deselects all cards in hand
- Click on splash screen skips animation
- Strength turns into 2s
- Demo round limit now tracked via Steam
- Seeded runs show seed in red - unseeded shows black

### Bugfixes

- Fixed bug where menu 'Play' button doesn't let you select deck/continue
- Fixed bug where completed collections only had 203 of 204 unlocks
- Fixed bug where Chicot was not disabling the current boss
- Fixed bug where debuffed Gold cards were returning to hand when played
- Fixed bug where The Hook crashes the game when no cards are left in hand
- Fixed bug where Foil/Holographic/Polychrome playing cards were not showing the effect on the back of the cards in some cases
- Fixed bug where nil high score was crashing the game
- Fixed bug where Juggler/Troubadour were adding random cards to your hand in the planetarium and tarot reading
- Fixed bug where num pad was not working as input for seeds
- Fixed bug where Raised Fist triggered on debuffed cards
- Fixed bug where duplicated Joker Stencil was not working during the next round
- Fixed Typo (reedeem -> redeem)
- Fixed bug where Ride the Bus was considering unscored cards
- Fixed bug where 8 Ball was considering unscored cards
- Fixed bug where Steel card description for The Chariot did not have '?'
- Fixed bug where debuffed cards behaved as if they had no suit
- Fixed bug where victory happened before saving the final hand result
