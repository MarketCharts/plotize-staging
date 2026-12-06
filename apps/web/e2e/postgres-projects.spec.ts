import {expect, test} from "@playwright/test";

test('hosted PNG preview and download use the authenticated queue',async ({page,request},info) => {
  const email='render-owner@example.test',password='fixture-password-only';
  const session=await (await request.post('http://127.0.0.1:8020/__test/seed',{data:{email,password}})).json();
  await page.goto('/login');
  await page.getByLabel('Email',{exact:true}).fill(email);
  await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page).toHaveURL(/\/import$/);
  const created=await page.request.post('/api/plotize/v1/projects/csv',{
    headers:{Origin:'http://localhost:3120'},multipart:{
      file:{name:'render.csv',mimeType:'text/csv',buffer:Buffer.from('timestamp,value\n2026-01-01T00:00:00Z,1\n2026-01-02T00:00:00Z,2\n')},
      options:JSON.stringify({title:'Hosted render',input_format:'single',time_column:'timestamp',value_columns:['value'],unit:'number'}),
    },
  });
  expect(created.status()).toBe(201);
  const p=await created.json();
  const base=`/api/plotize/v1/projects/${p.project_id}`;
  const chart=await page.request.put(base+'/chart',{headers:{Origin:'http://localhost:3120'},data:{expected_revision:1,chart_type:'line'}});
  expect(chart.status()).toBe(200);
  const revision=(await chart.json()).revision;
  const queued=await page.request.post(base+'/exports',{headers:{Origin:'http://localhost:3120'},data:{expected_revision:revision,format:'png'}});
  expect(queued.status()).toBe(202);
  const job=await queued.json();
  await page.goto(`/projects/${p.project_id}/chart`);
  await page.getByRole('button',{name:'Refresh preview',exact:true}).click();
  const rendered=await request.post('http://127.0.0.1:8020/__test/render-next',{
    headers:{Authorization:`Bearer ${session.access_token}`},timeout:90000,
  });
  expect(rendered.status()).toBe(200);
  const state=await (await page.request.get(`/api/plotize/v1/jobs/${job.job_id}`)).json();
  expect(state.status).toBe('succeeded');
  const image=await page.request.get(`/api/plotize/v1/artifacts/${state.artifact_id}/content`);
  expect(image.status()).toBe(200);
  expect(image.headers()['cache-control']).toContain('no-store');
  expect((await image.body()).subarray(0,4)).toEqual(Buffer.from([137,80,78,71]));
  await expect(page.locator('img.chart-preview')).toBeVisible();
  await expect.poll(() => page.locator('img.chart-preview').evaluate(
    (image: HTMLImageElement) => image.complete && image.naturalWidth > 0,
  )).toBe(true);
  await page.screenshot({path:info.outputPath('hosted-chart-preview.png'),fullPage:true});
  await page.goto('/account');
  await expect(page.getByRole('heading',{name:'Free plan'})).toBeVisible();
  const allowance = (name: string) => page.locator('.account-usage > div')
    .filter({has: page.getByText(name, {exact: true})});
  await expect(allowance('MP4 exports')).toContainText('3 available of 3');
  await expect(allowance('AI research')).toContainText('0 available of 0');
  await page.screenshot({path:info.outputPath('hosted-account-usage.png'),fullPage:true});
  await page.goto(`/projects/${p.project_id}/design#export`);
  const resolution = page.getByLabel('Video resolution');
  await expect(resolution.locator('option[value="1080"]')).toHaveJSProperty('disabled', true);
  await resolution.selectOption('720');
  await expect(page.getByText('720 x 1280 px',{exact:true})).toBeVisible();
});

test("hosted CSV review and confirmed choices survive reload without reupload", async ({page,request}) => {
  const email="durable-review@example.test",password="fixture-password-only";
  await request.post("http://127.0.0.1:8020/__test/seed",{data:{email,password}});
  await page.goto('/login');
  await page.getByLabel('Email',{exact:true}).fill(email);
  await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page).toHaveURL(/\/import$/);
  await page.locator('input[type=file]').setInputFiles({name:'durable.csv',mimeType:'text/csv',
    buffer:Buffer.from('timestamp,value\n2026-01-01T00:00:00Z,1\n2026-01-02T00:00:00Z,2\n')});
  const review=page.waitForResponse('**/api/plotize/v1/import-reviews/csv');
  await page.getByRole('button',{name:'Review data',exact:true}).click();
  const saved=await (await review).json();
  expect(saved.review_id).toBeTruthy();
  const selection={title:'Durable review title',input_format:'single',time_column:'timestamp',value_columns:['value'],unit:'number'};
  expect((await page.request.put(`/api/plotize/v1/import-reviews/${saved.review_id}/selection`,{
    headers:{Origin:'http://localhost:3120'},data:{selection},
  })).status()).toBe(200);
  await page.reload();
  await expect(page.getByLabel('Project title (optional)',{exact:true})).toHaveValue('Durable review title');
  await page.getByRole('button',{name:'Continue to chart selection',exact:true}).click();
  await expect(page).toHaveURL(new RegExp(`/projects/${saved.review_id}/chart`));
});

test("authenticated PostgreSQL projects can be listed, edited, reopened and deleted", async ({page, request}, info) => {
  const email = "postgres-owner@example.test", password = "fixture-password-only";
  const a = await (await request.post("http://127.0.0.1:8020/__test/seed", {data: {email, password}})).json();
  const b = await (await request.post("http://127.0.0.1:8020/__test/seed", {data: {email: "other-postgres-owner@example.test", password}})).json();
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/login");
  await page.getByLabel("Email", {exact: true}).fill(email);
  await page.getByLabel("Password", {exact: true}).fill(password);
  await page.getByRole("button", {name: "Sign in", exact: true}).click();
  await expect(page).toHaveURL(/\/import$/);

  // Real multipart BFF -> JWT -> PostgreSQL import, no provider calls.
  const created = await page.request.post("/api/plotize/v1/projects/csv", {
    headers: {Origin: "http://localhost:3120"},
    multipart: {
      file: {name: "measurements.csv", mimeType: "text/csv", buffer: Buffer.from("timestamp,value\n2026-01-01T00:00:00Z,10\n2026-01-02T00:00:00Z,20\n")},
      options: JSON.stringify({title: "Saved PostgreSQL measurements", input_format: "single", time_column: "timestamp", value_columns: ["value"], unit: "number"}),
    },
  });
  expect(created.status()).toBe(201);
  const project = await created.json();
  expect((await request.get(`http://127.0.0.1:8020/v1/projects/${project.project_id}`, {
    headers: {Authorization: `Bearer ${b.access_token}`, "X-User-ID": a.user.id},
  })).status()).toBe(404);
  const base = `/api/plotize/v1/projects/${project.project_id}`;
  const edited = await page.request.put(`${base}/ai-context`, {headers: {Origin: "http://localhost:3120"}, data: {expected_revision: 1, ai_context: "Saved test measurements"}});
  expect(edited.status()).toBe(200);
  await page.goto("/projects");
  const link = page.getByRole("link", {name: "Saved PostgreSQL measurements", exact: true});
  await expect(link).toBeVisible();
  expect((await page.request.get(`/api/plotize/v1/projects/project-${b.user.id}`)).status()).toBe(404);
  await page.screenshot({path: info.outputPath("projects-desktop.png"), fullPage: true});
  await link.click();
  await expect(page).toHaveURL(new RegExp(`/projects/${project.project_id}/chart`));
  await page.reload();
  expect((await (await page.request.get(base)).json()).project.ai_context).toBe("Saved test measurements");
  await page.goto("/projects");
  await expect(link).toBeVisible();
  await page.setViewportSize({width: 390, height: 844});
  await page.screenshot({path: info.outputPath("projects-mobile.png"), fullPage: true});
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  page.once("dialog", dialog => void dialog.accept());
  await page.locator("li").filter({has: link}).getByRole("button", {name: "Delete", exact: true}).click();
  await expect(link).toHaveCount(0);
  expect((await page.request.get(base)).status()).toBe(404);
  expect((await page.request.get(`/api/plotize/v1/projects/project-${a.user.id}`)).status()).toBe(200);
  expect(errors).toEqual([]);
});
