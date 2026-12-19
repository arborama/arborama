# Inventory fields

*CC BY 4.0.*

A tree record from an open inventory can size a tree's model (`arborama.trees.procedural.make_spec`, argument
`inv`). Any subset of these fields, in Arborama's own names and units:

| field | unit | sets |
|---|---|---|
| `height_m` | m | total height (the crown's returns are stretched to it above the crown base) |
| `dbh_cm` | cm | stem diameter at 1.4 m |
| `crown_height_m` | m | crown depth, so the crown base |
| `crown_diameter_m` | m | crown spread |
| `trunk_height_m` | m | height of the first fork |
| `trunk_lean_deg`, `crown_lean_deg` | degrees | leans |
| `stems` | count | number of stems |
| `transparency_pct` | % | sky seen through the crown from the side |

Fields from a record are labelled measured, with the inventory's name in the basis (`sources={"inventory": ...}`).
A command-line adapter that reads a CSV and matches records to crowns is planned; check an inventory's licence
before fusing it with a scene (an ODbL inventory keeps a fused table under ODbL).
