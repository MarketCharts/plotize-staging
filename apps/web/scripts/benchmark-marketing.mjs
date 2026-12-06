import {chromium, devices} from '@playwright/test';

const origin = process.argv[2] ?? 'http://localhost:3144';
const repetitions = Number(process.argv[3] ?? 3);
const browser = await chromium.launch();
const samples = {desktop: [], mobile: []};
try {
  for (const [mode, profile] of [['desktop', devices['Desktop Chrome']], ['mobile', devices['Pixel 7']]]) {
    for (let i = 0; i < repetitions; i++) {
      const context = await browser.newContext({...profile, viewport: mode === 'mobile' ? {width: 390, height: 844} : {width: 1440, height: 900}});
      try {
        const page = await context.newPage();
        const cdp = await context.newCDPSession(page);
        await cdp.send('Network.enable');
        await cdp.send('Network.setCacheDisabled', {cacheDisabled: true});
        await cdp.send('Network.emulateNetworkConditions', {
          offline: false, latency: mode === 'mobile' ? 150 : 30,
          downloadThroughput: (mode === 'mobile' ? 1.6 : 20) * 125000,
          uploadThroughput: (mode === 'mobile' ? 0.75 : 10) * 125000,
        });
        await cdp.send('Emulation.setCPUThrottlingRate', {rate: mode === 'mobile' ? 4 : 1});
        await page.addInitScript(() => {
          if (window !== window.top) return;
          window.measure = {lcp: null, shifts: [], events: []};
          for (const [type, handle] of [
            ['largest-contentful-paint', e => { window.measure.lcp = e.startTime; }],
            ['layout-shift', e => { if (!e.hadRecentInput) window.measure.shifts.push([e.startTime, e.value]); }],
            ['event', e => { if (e.interactionId) window.measure.events.push(e.duration); }],
          ]) new PerformanceObserver(list => list.getEntries().forEach(handle)).observe({type, buffered: true, durationThreshold: 16});
        });
        await page.goto(origin, {waitUntil: 'load'});
        // Fixed observation window for initial resources, not a Lighthouse score.
        await page.waitForTimeout(3000);
        const initial = await page.evaluate(() => {
          const nav = performance.getEntriesByType('navigation')[0];
          const resources = performance.getEntriesByType('resource');
          const sum = entries => entries.reduce((n, item) => n + item.transferSize, 0);
          let cls = 0, burst = 0, first = -Infinity, last = -Infinity;
          for (const [t, shift] of window.measure.shifts) {
            if (t - first >= 5000 || t - last >= 1000) {first = t; burst = 0;}
            last = t; burst += shift; cls = Math.max(burst, cls);
          }
          const scripts = resources.filter(r => /\.js(?:$|\?)/.test(r.name));
          return {load_ms: Math.round(nav.loadEventEnd), lcp_ms: Math.round(window.measure.lcp), cls: +cls.toFixed(4),
            transfer_bytes: nav.transferSize + sum(resources), js_transfer_bytes: sum(scripts),
            js_decoded_bytes: scripts.reduce((n, r) => n + r.decodedBodySize, 0),
            mp4_requests: resources.filter(r => r.name.endsWith('.mp4')).length,
            mp4_bytes: sum(resources.filter(r => r.name.endsWith('.mp4')))};
        });
        const clock = Date.now();
        await page.getByRole('link', {name: 'Try interactive demo'}).click();
        const iframe = page.locator('#demo').frameLocator('iframe');
        await iframe.getByRole('button', {name: 'Play', exact: true}).waitFor();
        const demoReady = Date.now() - clock;
        const styling = Date.now();
        await page.locator('#demo').getByRole('button', {name: 'Orchard'}).click();
        await iframe.locator('path[stroke="#A3BAFF"]').first().waitFor();
        const styleUpdate = Date.now() - styling;
        await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        const interaction = await page.evaluate(() => window.measure.events.length ? Math.max(...window.measure.events) : null);
        samples[mode].push({...initial, demo_ready_ms: demoReady, swatch_update_ms: styleUpdate, max_event_ms: interaction});
      } finally {await context.close();}
    }
  }
} finally {await browser.close();}
const median = values => values.length ? [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)] : null;
console.log(JSON.stringify({samples, medians: Object.fromEntries(Object.entries(samples).map(([mode, runs]) =>
  [mode, Object.fromEntries(Object.keys(runs[0]).map(key => [key, median(runs.map(run => run[key]).filter(value => value != null))]))]))}, null, 2));
