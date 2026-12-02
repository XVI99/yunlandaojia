async (page) => {
  const checks = [];
  const errors = [];
  const onError = error => errors.push(error.message);
  page.on('pageerror', onError);
  const check = (name, good) => {
    checks.push({ name, passed: !!good });
    if (!good) throw new Error(name);
  };
  const listResponse = () => page.waitForResponse(response => response.url().includes('/consumerQueryList') && response.status() === 200);
  const firstPromise = listResponse();
  await page.goto('http://127.0.0.1:5175/#/subPages/order/index');
  const firstResponse = await firstPromise;
  const first = (await firstResponse.json()).data;
  await page.waitForFunction(() => document.querySelectorAll('.timeList > .item').length === 10);
  check('browser first page displays ten course orders', first.length === 10 && first.every(order => /^[0-9]{19}$/.test(order.id)));
  check('browser list handled by the order manager', firstResponse.headers()['x-orders-application'] === 'jzo2o-orders-manager');

  const secondPromise = listResponse();
  await page.mouse.move(220, 690);
  await page.mouse.wheel(0, 4500);
  const secondResponse = await secondPromise;
  const second = (await secondResponse.json()).data;
  await page.waitForFunction(count => document.querySelectorAll('.timeList > .item').length === count, first.length + second.length);
  check('scrolling requests the previous page final cursor', new URL(secondResponse.url()).searchParams.get('sortBy') === String(first[first.length - 1].sortBy));
  const ids = [...first, ...second].map(order => order.id);
  check('scrolling appends the remaining orders without duplicates', second.length > 0 && new Set(ids).size === ids.length);

  const pendingPromise = listResponse();
  await page.locator('.tabItem').filter({ hasText: '待支付' }).click();
  const pendingResponse = await pendingPromise;
  const pending = (await pendingResponse.json()).data;
  await page.waitForFunction(() => document.querySelectorAll('.timeList > .item').length === 10);
  check('switching status starts a new cursor query', pending.every(order => order.ordersStatus === 0) && !new URL(pendingResponse.url()).searchParams.get('sortBy'));
  const allPromise = listResponse();
  await page.locator('.tabItem').filter({ hasText: '全部' }).click();
  const allRows = (await (await allPromise).json()).data;
  await page.waitForFunction(() => document.querySelectorAll('.timeList > .item').length === 10);
  await page.screenshot({ path: 'output/playwright/chapter10-orders-list.png' });

  // Select a genuinely submitted order, rather than the intentionally partial routing fixtures.
  const order = allRows.find(item => item.ordersStatus === 0 && BigInt(item.id) % 10000000000n < 100000n);
  if (!order) throw new Error('No submitted pending order available for detail check');
  const detailPromise = page.waitForResponse(response => response.url().includes('/consumer/orders/' + order.id) && response.status() === 200);
  await page.locator('.timeList > .item .itemCon').nth(allRows.findIndex(item => item.id === order.id)).click();
  const detail = (await (await detailPromise).json()).data;
  await page.getByText(order.id, { exact: true }).waitFor();
  check('detail displays the numeric identifier and pending state', await page.getByText('订单待支付', { exact: true }).isVisible());
  await page.screenshot({ path: 'output/playwright/chapter10-order-detail.png' });
  await page.getByText('去支付', { exact: true }).click();
  await page.getByText('订单总价', { exact: true }).waitFor();
  await page.waitForFunction(() => !document.body.innerText.includes('NaN'));
  check('payment page shows the server total and payable amount', await page.getByText(Number(detail.totalAmount) + '元', { exact: true }).isVisible() && await page.getByText(Number(detail.realPayAmount).toFixed(2) + '元', { exact: true }).first().isVisible());
  check('payment navigation only passes the order identifier', new URLSearchParams(page.url().split('?')[1]).size === 1);
  await page.screenshot({ path: 'output/playwright/chapter10-payment-amount.png' });
  check('no uncaught JavaScript errors in the verified flow', errors.length === 0);
  page.off('pageerror', onError);
  return { passed: true, checks, firstPage: first.length, secondPage: second.length, uncaughtErrors: errors };
}
