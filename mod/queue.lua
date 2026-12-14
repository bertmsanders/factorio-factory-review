-- A list of steps to run one at a time, in order.
-- Steps added while a step runs go right after it, before the ones already waiting.
return function()
  local steps = {}
  local at = nil
  local queue = {}

  function queue.defer(step)
    if at then
      table.insert(steps, at, step)
      at = at + 1
    else
      table.insert(steps, step)
    end
  end

  -- Runs the next step. Returns true if there are more.
  function queue.run()
    local step = table.remove(steps, 1)
    if step then
      at = 1
      step()
      at = nil
    end
    return #steps > 0
  end

  -- How many steps are waiting, not counting any that they will add.
  function queue.left()
    return #steps
  end

  return queue
end
