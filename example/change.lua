-- An example for scripts/simulate.py --change: this runs once, at the start of the second simulation.
-- It can use anything a Factorio mod can. This one fits the map of example/simulation.json, not yours.
local s = game.surfaces.nauvis

-- Two turrets with ammo next to the chests that the biters go for.
for _, x in pairs{6, 10} do
  s.create_entity{name = "gun-turret", position = {x, -40}, force = "player"}.insert{name = "firearm-magazine", count = 50}
end

-- A third drill on new ore, next to the two that run the whole time.
for x = -1, 1 do
  for y = -1, 1 do s.create_entity{name = "iron-ore", position = {8.5 + x, 8.5 + y}, amount = 100000} end
end
s.create_entity{name = "electric-mining-drill", position = {8.5, 8.5}, direction = defines.direction.north, force = "player"}
s.create_entity{name = "steel-chest", position = {8.5, 6.5}, force = "player"}
