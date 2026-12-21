-- Runs only in the local PoB 2 Autoshop window. Use its own Trader queue,
-- account and rate limiter. Only listing data leaves the client.
local json = require("dkjson")
local dir = "../../../work/pob-trade/"
local nextPoll, heartbeat, lastId, lastState = 0, 0
local function write(name, value)
    local file = io.open(dir .. name, "wb")
    if not file then return false end
    local ok = file:write(value)
    file:close()
    return ok
end

local function validId(s)
    return type(s) == "string" and #s <= 1500 and s:match("^[%w_%-]+$")
end

local function send(client, req)
    local function reply(data)
        if os.time() >= req.expires then return end
        local name = req.id .. ".json"
        if write(name .. ".tmp", json.encode(data or {error = true})) then
            os.rename(dir .. name .. ".tmp", dir .. name)
        end
    end
    if req.op == "search" and type(req.league) == "string" and #req.league <= 400
            and not req.league:find("[/\\?#%c]") and req.league:find("[^%. ]")
            and type(req.query) == "string" and #req.query <= 100000 then
        local body = json.decode(req.query)
        if type(body) ~= "table" or type(body.query) ~= "table" or type(body.sort) ~= "table" then
            return reply()
        end
        client:PerformSearch("poe2", req.league, req.query, function(data, err)
            if err and err ~= "No Matching Results Found" then return reply() end
            if not data or not validId(data.id) or type(data.result) ~= "table" then return reply() end
            reply({id = data.id, result = data.result, total = data.total})
        end)
    elseif req.op == "fetch" and validId(req.queryId) and type(req.ids) == "string" then
        local ids = {}
        for id in req.ids:gmatch("[^,]+") do
            if not validId(id) or #ids >= 10 then return reply() end
            table.insert(ids, id)
        end
        if #ids == 0 or table.concat(ids, ",") ~= req.ids then return reply() end
        -- FetchResultBlock converts to rendered tooltips. Preserve structured item fields
        -- for the calculator, and discard seller, whisper and account details.
        table.insert(client.requestQueue.fetch, {
            url = client.hostName .. "api/trade2/fetch/" .. req.ids .. "?query=" .. req.queryId,
            callback = function(raw, err)
                if err or type(raw) ~= "string" then return reply() end
                local data = json.decode(raw)
                if type(data) ~= "table" or type(data.result) ~= "table" then return reply() end
                local rows = {}
                for _, row in pairs(data.result) do
                    if type(row) == "table" and row.listing and row.item and validId(row.id) then
                        table.insert(rows, {id = row.id, item = row.item,
                            listing = {price = row.listing.price, fee = row.listing.fee}})
                    end
                end
                reply({result = rows})
            end,
        })
    else
        reply()
    end
end

local function poll()
    local now = GetTime()
    if now < nextPoll then return end
    nextPoll = now + 150
    local build = main.mode == "BUILD" and main.modes.BUILD
    local trader = build and build.itemsTab and build.itemsTab.tradeQuery
    local client = trader and trader.tradeQueryRequests
    local state = client and main.api and main.api.authToken and "authenticated" or "sign-in-required"
    if now >= heartbeat or state ~= lastState then
        if write("session", state) then heartbeat, lastState = now + 2000, state end
    end
    if state ~= "authenticated" then return end
    if not main.onFrameFuncs.TradeQueryRequests then client:ProcessQueue() end
    local file = io.open(dir .. "request.json", "rb")
    if not file then return end
    local raw = file:read(150000)
    file:close()
    local req = raw and json.decode(raw)
    if type(req) ~= "table" or type(req.id) ~= "string" or #req.id ~= 32
            or not req.id:match("^%x+$") or type(req.expires) ~= "number" then return end
    if req.expires <= os.time() then
        os.remove(dir .. "request.json")
    elseif req.id ~= lastId and req.expires <= os.time() + 60 then
        lastId = req.id
        send(client, req)
    end
end

-- An invalid local message must never interrupt the player's build editor.
return function() pcall(poll) end
