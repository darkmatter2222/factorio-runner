-- Private fonts for the livestream overlay. Keep the rest of the game's UI at its normal scale.
data:extend({
  {type='font', name='runner-hud-body', from='default', size=3*data.raw.font.default.size},
  {type='font', name='runner-hud-title', from='default-bold', size=3*data.raw.font['heading-1'].size}
})
