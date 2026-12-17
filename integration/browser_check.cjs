const { chromium } = require('playwright');
(async () => {
 const browser = await chromium.launch({channel:'chrome',headless:true});
 try {
 const admin = await browser.newPage();
 await admin.goto('http://127.0.0.1:5173');
 await admin.getByRole('button',{name:/管理员 admin/}).click();
 await admin.waitForURL('**/admin');
 const passage = '宿舍约定可以先安排固定的安静时段，再由同学共同协商调整。'.repeat(4);
 const names = ['web-accept.txt', 'web-second.txt'];
 await admin.locator('input[type=file][multiple]').setInputFiles(names.map(name =>
   ({name, mimeType:'text/plain', buffer:Buffer.from(passage)})));
 const completed = names.map(name => admin.waitForResponse(async response => {
   if (!response.url().endsWith('/upload')) return false;
   const body = await response.json().catch(() => null);
   return body?.data?.file_name === name && body?.data?.status === 'READY';
 }));
 await admin.getByRole('button',{name:/批量上传并入库/}).click();
 await Promise.all(completed);
 console.log('PASS | 浏览器批量上传两份文件 |', names.join(', '));
 const single = admin.waitForResponse(r=>r.url().endsWith('/upload') && r.status() === 200);
 await admin.locator('input[type=file]:not([multiple])').setInputFiles({name:'web-single.txt',mimeType:'text/plain',buffer:Buffer.from(passage)});
 const doc=(await (await single).json()).data;
 if(doc.status !== 'READY') throw Error(JSON.stringify(doc));
 console.log('PASS | 浏览器管理员上传 |',doc.file_name,doc.status,doc.chunk_count);
 const page=await browser.newPage();
 await page.goto('http://127.0.0.1:5173');
 await page.getByRole('button',{name:/学生 student/}).click();
 await page.waitForURL('**/student');
 await page.getByText('混合检索',{exact:false}).last().click();
 await page.getByPlaceholder('例如：和室友相处不来怎么办？').fill('宿舍约定可以先安排固定的安静时段');
 await page.getByRole('button',{name:'检索',exact:true}).click();
 await page.locator('.ev-card').filter({hasText:'web-single.txt'}).first().click();
 await page.locator('.detail-excerpt').waitFor();
 if(await page.locator('.detail-excerpt').innerText() !== passage) throw Error('摘录不同');
 const downloadEvent = page.waitForEvent('download');
 await page.getByRole('button',{name:'下载原文'}).click();
 const original = await downloadEvent;
 if (original.suggestedFilename() !== 'web-single.txt' ||
     require('fs').readFileSync(await original.path(),'utf8') !== passage) throw Error('下载原件不符');
 console.log('PASS | 浏览器下载原件并逐字核对');
 console.log('PASS | 学生浏览器检索并回查上传内容 | web-single.txt');
 } finally {await browser.close();}
})().catch(e=>{console.error(e.message);process.exitCode=1});
