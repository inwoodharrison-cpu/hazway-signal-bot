"""Run directly with Python, Playwright and Chromium. No production API calls."""
import shutil
import threading
import time
import unittest
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer

from playwright.sync_api import sync_playwright
from preview_floor import Demo


class DeskViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Demo)
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.url = f'http://127.0.0.1:{cls.server.server_port}/?view=floor'
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(
            executable_path=shutil.which('chromium'), args=['--enable-unsafe-swiftshader'])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.errors = []

    def page(self, mobile=False):
        p = self.browser.new_page(
            viewport={'width': 390, 'height': 844} if mobile else {'width': 1100, 'height': 675},
            has_touch=mobile, is_mobile=mobile, reduced_motion='reduce')
        self.addCleanup(p.close)
        p.on('pageerror', lambda exc: self.errors.append(str(exc)))
        return p

    def test_without_webgl(self):
        p = self.page()
        p.add_init_script("""const ctx = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function(kind,...args){
            return kind==='webgl2' ? null : ctx.call(this,kind,...args)
          }""")
        p.goto(self.url)
        p.wait_for_selector('#floor .dk')
        self.assertEqual(p.locator('#floor .dk').count(), 24)
        p.locator('[data-v=rings]').click()
        p.wait_for_selector('#rx:visible')
        self.assertFalse(self.errors)

    def test_desktop(self):
        self.walkthrough(False)

    def test_touch(self):
        self.walkthrough(True)

    def walkthrough(self, mobile):
        p = self.page(mobile)
        stamp = None

        def fixture(route):
            result = route.fetch()
            data = result.json()
            if stamp:
                data['councils'][0]['t'] = stamp
            route.fulfill(response=result, json=data)

        p.route('**/api/state', fixture)
        p.goto(self.url)
        p.wait_for_selector('#studioMessage[hidden]', state='attached')
        # Observe the real scene camera so a layout change cannot break hit tests.
        p.evaluate("""async () => {
            const T = await import('/static/floor/three.module.min.js')
            const update = T.PerspectiveCamera.prototype.updateMatrixWorld
            T.PerspectiveCamera.prototype.updateMatrixWorld = function(...args) {
                if (this.far === 125) window.testCamera = this
                return update.apply(this,args)
            }
        }""")

        def until(expr, arg=None):
            deadline = time.monotonic() + 12
            while not p.evaluate(expr, arg):
                if time.monotonic() > deadline:
                    self.fail(f'Camera did not reach {expr}')
                p.wait_for_timeout(80)

        def press(selector):
            node = p.locator(selector)
            node.tap() if mobile else node.click()

        def hit(x, y, z):
            xy = p.evaluate("""async pt => {
                const T = await import('/static/floor/three.module.min.js')
                const v = new T.Vector3(...pt).project(window.testCamera)
                const r = document.querySelector('#scene3d').getBoundingClientRect()
                return [r.left+(1+v.x)*r.width/2, r.top+(1-v.y)*r.height/2]
            }""", [x, y, z])
            p.touchscreen.tap(*xy) if mobile else p.mouse.click(*xy)

        press('[data-action=home]')
        until('!!window.testCamera')
        hit(-4.45, 1.71, 5)
        panel = p.locator('#agentPanel')
        panel.wait_for()
        self.assertEqual(panel.locator('h3').inner_text(), 'Scanner')
        self.assertIn('Scanning three setups', panel.inner_text())
        press('[data-action=close]')
        press('[data-action=outside]')
        until('testCamera.position.x < -3')
        if mobile:
            session = p.context.new_cdp_session(p)

            def touch(kind, coords):
                session.send('Input.dispatchTouchEvent', {
                    'type': kind, 'touchPoints': [dict(id=i, x=x, y=y) for i, (x, y) in enumerate(coords)]})

            touch('touchStart', [(155, 422)])
            touch('touchMove', [(258, 454)])
            touch('touchEnd', [])
        else:
            p.mouse.move(440, 300)
            p.mouse.down()
            p.mouse.move(625, 320)
            p.mouse.up()
        until('testCamera.position.z < 14')
        distance = p.evaluate('testCamera.position.length()')
        if mobile:
            touch('touchStart', [(160, 400), (230, 400)])
            touch('touchMove', [(120, 400), (270, 400)])
            touch('touchEnd', [])
        else:
            p.mouse.wheel(0, -240)
        until('d => testCamera.position.length() < d*.85', arg=distance)
        self.assertTrue(panel.is_hidden())
        press('[data-action=home]')
        until('Math.abs(testCamera.position.x)<.01')
        hit(0, 2.48, -5.29)
        panel.wait_for()
        self.assertIn('WAIT', panel.inner_text())
        press('[data-action=close]')
        press('[data-v=rings]')
        until('testCamera.fov===30 && testCamera.position.y>15')
        hit(0, .5, -3.82)
        panel.wait_for()
        self.assertEqual(panel.locator('h3').inner_text(), 'Scanner')
        press('[data-action=close]')
        press('[data-v=terminals]')
        self.assertEqual(p.locator('#floor .dk').count(), 24)
        press('[data-v=floor]')
        stamp = datetime.now(timezone.utc).isoformat()
        p.wait_for_selector('#studio [data-action=council].active')
        self.assertTrue(p.locator('#cov').is_hidden())
        self.assertFalse(self.errors)


if __name__ == '__main__':
    unittest.main()
