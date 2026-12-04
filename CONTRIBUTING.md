# Contributing to BentoKit

Contributions that raise visual craft, add clean native macOS rendering primitives, or sharpen the automated linter are very welcome.

## Design Standards

Before opening a merge request, make sure your changes follow the core craft rules:

1. **Zero AI slop.** No outlines or stroke borders around cards or inner boxes, no flat CSS/SVG fake macOS app icons, no muddy drop shadows on white tiles, no ALL-CAPS eyebrow labels, no sparkle emojis, and no em dashes (`U+2014`).
2. **Real Apple renderers only.**
   - App and tool icons must be authored as `.icon` bundles and rendered via Apple Icon Composer (`ictool --design-generation 27`) through `apple-bento/tools/make_icon.py`.
   - Hero wordmarks, glyph strips, and keycaps use real macOS SwiftUI `.glassEffect` rendered offscreen through Core Animation `CARenderer`.
   - 3D hardware frames (`device3d.swift`) and 3D perspective UI stages (`tilt3d.swift`) composite real user screenshots with native Metal / SceneKit lighting.
3. **Zero upscaling and strict legibility.** Never weaken `bin/compose`'s 1:1 scale guard, 2 px clean-ring check, or `lint.py`'s legibility and sentence-case rules.
4. **Verify visually.** Always compile (`./apple-bento/tools/compile.sh`), render the included examples with `render_bento.py` (`0` errors, `0` warnings), and inspect the full PNG and 100% tile crops before submitting.
