// Exercise the actual inline viewer, without a server or an interactive browser.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { setImmediate } from 'node:timers/promises'
import vm from 'node:vm'

const source = readFileSync(new URL('../src/blog_preview.mjs', import.meta.url), 'utf8')
const start = source.indexOf('function viewer()')
const end = source.indexOf('\nlet page =', start)
assert(start >= 0 && end > start, 'Cannot locate the live viewer script')
const script = new vm.Script(source.slice(start, end) + '\nviewer()')

function page(revision) {
    return { revision, sync:revision, html:'<p>Revision ' + revision + '</p>', position:.4, error:'' }
}

async function exercise(name, failures) {
    const output = { textContent:'' }
    const frames = new Set()
    const requests = []
    const timers = new Map()
    let response = page(1), closes = 0, timer = 0
    const context = {
        performance, AbortController,
        window:{ addEventListener() {}, close() { closes++ } },
        document:{
            querySelector:() => output,
            querySelectorAll:() => [...frames],
            createElement(tag) {
                assert.equal(tag, 'iframe')
                return {
                    style:{},
                    contentDocument:{
                        querySelectorAll:() => [],
                        addEventListener() {},
                        scrollingElement:{scrollHeight:500, clientHeight:200},
                    },
                    remove() { frames.delete(this); this.isConnected = false },
                }
            },
            body:{
                append(frame) {
                    frames.add(frame)
                    frame.isConnected = true
                    frame.onload()
                },
            },
        },
        setTimeout(handler, delay) {
            timers.set(++timer, {handler, delay})
            return timer
        },
        clearTimeout(id) { timers.delete(id) },
        async fetch(url) {
            requests.push(url)
            if (response === 'offline') throw new TypeError('Network temporarily unavailable')
            return {ok:true, status:200, async json() {
                if (response === 'bad-json') return JSON.parse('{')
                return response
            }}
        },
    }
    async function tick(reply) {
        assert.equal(timers.size, 1, name + ' should have one pending poll')
        const [[id, {handler, delay}]] = timers
        assert(Number.isFinite(delay) && delay > 0, 'Expected a delayed retry')
        timers.delete(id)
        response = reply
        await handler()
        await setImmediate()
    }
    script.runInNewContext(context)
    await setImmediate()
    assert.equal(frames.size, 1)
    const [first] = frames
    assert.equal(first.srcdoc, page(1).html)
    for (const failure of failures) {
        await tick(failure)
        assert.equal(closes, 0, name + ' must not close the preview')
        assert.equal(frames.size, 1)
        assert(frames.has(first) && first.isConnected && !first.style.visibility,
               'Keep the last successfully displayed frame visible')
        assert.equal(requests.at(-1), 'status/1')
    }
    await tick(page(2))
    assert.equal(closes, 0)
    assert.equal(frames.size, 1)
    assert.equal([...frames][0].srcdoc, page(2).html)
    assert.equal(output.textContent, '', 'Clear stale error after recovery')
    await tick({close:true})
    assert.equal(requests.at(-1), 'status/2')
    assert.equal(closes, 1, 'Explicit close should dismiss the browser window')
    assert.equal(timers.size, 0, 'Stop polling after explicit close')
    console.log(name + ' retained the article, recovered and closed on request')
}

await exercise('One failed fetch', ['offline'])
await exercise('Consecutive failed fetches', ['offline', 'offline', 'offline'])
await exercise('Invalid status JSON', ['bad-json'])
