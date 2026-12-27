-- Private fonts for the livestream overlay. Keep the rest of the game's UI at its normal scale.
local function scaled(font) return math.floor(1.95*font.size+0.5) end
data:extend({
  {type='font', name='runner-hud-compact', from='default-bold', size=20},
  {type='font', name='runner-hud-body', from='default', size=scaled(data.raw.font.default)},
  {type='font', name='runner-hud-title', from='default-bold', size=scaled(data.raw.font['heading-1'])}
})
