data:extend({
  {type = "bool-setting", name = "factory-report-enabled", setting_type = "runtime-global", default_value = true, order = "a"},
  {type = "double-setting", name = "factory-report-interval", setting_type = "runtime-global", default_value = 30, minimum_value = 1, maximum_value = 1440, order = "b"},
  {type = "int-setting", name = "factory-report-step-gap", setting_type = "runtime-global", default_value = 1, minimum_value = 0, maximum_value = 60, order = "c"},
  {type = "int-setting", name = "factory-report-keep", setting_type = "runtime-global", default_value = 100, minimum_value = 0, maximum_value = 10000, order = "d"},
  {type = "bool-setting", name = "factory-report-announce", setting_type = "runtime-global", default_value = false, order = "e"},
  {type = "string-setting", name = "factory-report-who", setting_type = "runtime-global", default_value = "server", allowed_values = {"server", "admins", "everyone"}, order = "f"},
})
