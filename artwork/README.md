# Artwork source

Playing the game needs nothing in this folder. It rebuilds the `web/fx-*.webp` images.

- `kit.py`: the 3D models (locomotive, wagons, dominoes, track, signals, scenery), built in code
- `render.py`: sets up and renders each picture
- `pack.py`: cleans up the renders and saves them as small WebP files
- `paint.py`: paints the plain wagons (`car.webp`, `car2.webp`) in every train's color
- `lights.py`: turns the lamps of the station (`depot.webp`) and the barriers (`endleft.webp`, `endright.webp`) off for the day, and makes their light for the evening, with the locomotives'

It needs [Blender 4.5 LTS](https://www.blender.org/download/lts/4-5/) and, for the other three,
Python with `pillow` and `numpy`. `LOGO_FONT` is the path to `AlfaSlabOne-Regular.ttf` from
[Google Fonts](https://fonts.google.com/specimen/Alfa+Slab+One).

```sh
export LOGO_FONT=/path/to/AlfaSlabOne-Regular.ttf
blender -b -P artwork/render.py -- renders loco0 loco1 loco2 loco3 loco4 loco5 loco6 loco7 loco8 loco9 loco10
blender -b -P artwork/render.py -- renders cars tiles faces signals buffers props track siding1 siding2 siding3 siding4 siding5 siding6 siding7 siding8 siding9 ground planks logo hero
python3 artwork/pack.py renders web
python3 artwork/paint.py web
for n in depot endleft endright; do cp web/fx-$n.webp artwork/$n.webp; done     # straight after pack.py
python3 artwork/lights.py web
```

Set `QUICK=1` for fast drafts. The sizes in `web/fancy.css` match the camera windows passed
to `shoot()` in `render.py`, so change them together.
