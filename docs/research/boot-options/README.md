# DS213 start-up pictures

[Compare all eight pictures at 2×](overview.png). Each picture fills the 400 × 240 screen.

| Number | Name | Idea |
| --- | --- | --- |
| [1](option-1.png) | Vermilion press | Two lines of bold, slanted type fill a red poster. |
| [2](option-2.png) | Wire script | A gold trace spells TRAFOIA between two terminals. |
| [3](option-3.png) | Case study | A blue engineering drawing shows the scope above its title block. |
| [4](option-4.png) | Green glass | A green figure eight glows on the grid of a rounded tube. |
| [5](option-5.png) | Rising edge | A single rising edge cuts through a blue disc above the name. |
| [6](option-6.png) | Night shift | A pixel-art lamp lights a scope and probe on a workbench. |
| [7](option-7.png) | Field card | A pocket reference pairs the channel letters with their types and shows the Auto Set shortcut. |
| [8](option-8.png) | Signal kite | A paper kite flies above a looping line with ribbon bows. |

## Use a picture on the scope

1. Choose a number. From the repository root, run the command below with that number in the PNG filename. It needs Python and Pillow.

   ```sh
   python tools/usb_files/make_usb_files.py logo docs/research/boot-options/option-1.png
   ```

2. Copy the resulting `LOGO.BMP` to the top level of the scope’s USB disk. Eject the disk and restart the scope.
3. Your picture appears after the bootloader logo for about 1.5 seconds. Press any key to skip it.

To redraw the PNGs, run `python docs/research/boot-options/render_boot.py` from the repository root. The script includes its own lettering.
