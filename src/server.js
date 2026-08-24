#!/usr/bin/env node
import { createApiServer } from './api/server.js'
import { getEnergySettings } from './energy/config/settings.js'

const settings = getEnergySettings()
const server = createApiServer({
  settings,
  workspace: process.env.AGENT_WORKSPACE ?? process.cwd(),
  provider: process.env.AGENT_PROVIDER,
})

server.listen(settings.apiPort, settings.apiHost, () => {
  console.log(`EnergyStorageAgent V8 API listening on http://${settings.apiHost}:${settings.apiPort}`)
})
