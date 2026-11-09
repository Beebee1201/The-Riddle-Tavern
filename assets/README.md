# LPC character assets

Source: https://github.com/LiberatedPixelCup/Universal-LPC-Spritesheet-Character-Generator

Only selected PNG character layers from `spritesheets/` are included under `web/assets/lpc/`. They are used as 64x64 frames, facing down (walk sheet, first column, third row). The original PNGs are preserved. Runtime Canvas composition / recoloring produces the displayed avatar.

`SELECTED-CREDITS.csv` records each bundled file, its upstream path and original authors / license choices. `LPC-CREDITS.csv` preserves the full upstream credit table retrieved for this version. See the original URLs in those tables for each asset's license terms. When an asset offers multiple licenses, it is used under OGA-BY 3.0 when available; otherwise under CC-BY-SA 3.0 or CC-BY 4.0 as recorded in `SELECTED-CREDITS.csv`. Modified artwork must retain the selected artwork license. The project does not incorporate the upstream GPL generator code.

Credits are discoverable through the UI's "素材與製作資訊" link. Redistribute these credit files together with the assets. Do not assume that all LPC artwork has the same license.

The expanded catalog bundles 58 PNG layers: both body shapes, matching clothing / lower-body / shoe variants, 16 hairstyles (including left/right extensions for straight long hair) and optional headwear. Some upstream assets are pre-colored files inside `walk/white.png`; their actual download path is recorded in `SELECTED-CREDITS.csv`, with attribution inherited from the corresponding animation entry in the upstream credit table. The headband offers OGA-BY 3.0+ (recorded as supplied).

`web/assets/avatar-catalog.json` is the shared source of render paths and supported options. `tools/fetch_avatar_assets.py` is an optional maintainer tool to fetch the curated expansion from official upstream and update source hashes; normal startup does not download any art.
