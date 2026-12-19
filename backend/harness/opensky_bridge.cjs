'use strict'

const { readFileSync } = require('node:fs')
const path = require('node:path')

async function main() {
  const { baseUrl, model, key, messages } = JSON.parse(readFileSync(0, 'utf8'))
  const { CustomGateway } = require(path.join(process.argv[2], 'app', 'vercel.js'))

  // Use Opensky's provider and response handling with Taskey's text-only
  // conversation. This process has no screenshot, desktop input, or browser tools.
  class ChatGateway extends CustomGateway {
    payload() {
      return { model, messages, response_format: { type: 'json_object' }, max_tokens: 2400 }
    }
  }

  const response = await new Promise((resolve, reject) => {
    const client = new ChatGateway(key, {
      baseUrl,
      model,
      preferences: '',
      arm() {},
      status() {},
      frame: async () => '',
      act: async () => { throw new Error('Desktop actions are disabled in Taskey chat.') },
      done: resolve,
      error: reject,
    })
    client.ask('Taskey text conversation').catch(reject)
  })
  process.stdout.write(response)
}

main().catch(() => {
  process.exitCode = 1
})
