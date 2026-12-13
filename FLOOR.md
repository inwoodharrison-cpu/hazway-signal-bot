# Hazway Desk in 3D

Choose **3D Floor** in the Desk header or use **The Team** below the chart. Open `/?view=floor` or `/?view=rings` to start expanded. The last selected view is remembered on this device.

- Drag with the mouse or one finger to orbit. Choose **Outside** for a cutaway. Zoom with the wheel, pinch or +/−. Pan with two fingers, Shift-drag or the pan control. The home icon resets the camera.
- Select either monitor, an android, or a node in Rings for the agent's note and UK activity log. **Find agent** jumps directly to any seat. In Rings, the inner circle shows the call sequence, the middle circle shows market readers and the outer circle shows research and system agents.
- **Council** opens the latest recorded setup and vote reasons. Choose **Replay meeting** to see the team gather. Click the board for the full briefing. Escape closes the inspector or exits the expanded view.
- **Terminals** retains the original agent grid. Browsers without WebGL 2 use the standard grid and 2D Rings.

## What the room shows

The desk reuses the dashboard's state and candle polls. The upper monitors display XAUUSD charts across the available time frames. The lower monitors show individual agent feeds. The 3D scene sends no orders or messages.

A new council record starts a visual reconstruction on the visible Floor. The bot has already computed the decision when the record arrives. Everyone attends. Only the votes present in the record count. Visors at the table show support in mint, opposition or a veto in red, neutral in amber and observers in grey. The dial shows the server's weighted support. The decision alone does not confirm a Telegram post. A standalone webhook that bypasses the council does not invent a meeting.

The briefing reads the stop and targets directly from the setup, including WAIT and SKIP decisions. The bot keeps recent council records in memory. After a restart, the screen shows the market until the next council.

## Isolated preview

From the repository root, run `python tools/preview_floor.py` and open [the floor](http://127.0.0.1:3000/?view=floor). The preview uses Python's standard library and synthetic fixtures. It does not launch FastAPI, use credentials or run the strategy engine.

For the browser regression checks, use a development environment with Python Playwright and Chromium installed. Run `python tools/test_floor.py -v`. The tests start a separate temporary local server and cover desktop input, emulated touch gestures, screen and node selection, the council trigger, the terminal grid and WebGL fallback.

## Assets

FastAPI serves `static/floor/` alongside the existing chart library. Three.js 0.180.0 is vendored from the npm distribution as `three.module.min.js` and `three.core.min.js` with its MIT license. No Node build or external 3D CDN is required. The London panorama is an AI-generated backdrop. The room, displays, rings and figures use browser-rendered geometry and canvas textures.
