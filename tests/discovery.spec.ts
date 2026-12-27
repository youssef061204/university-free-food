import {test,expect} from '@playwright/test';
test('campus, budget, saved and details',async({page})=>{
 await page.goto('http://127.0.0.1:5173/');
 await expect(page.getByRole('heading',{name:'Good food. Little money.'})).toBeVisible();
 await page.getByLabel('University').selectOption('mcmaster');
 await expect(page.getByText("Domino's $10 pizza")).toBeVisible();
 await page.getByRole('button',{name:'$5',exact:true}).click();
 await expect(page.getByText("Domino's $10 pizza")).toHaveCount(0);
 await page.getByRole('button',{name:'Any',exact:true}).click();
 await page.getByText("Domino's $10 pizza").click();
 await expect(page.getByRole('link',{name:'Original source'})).toHaveAttribute('href','https://msumcmaster.ca/info/savings/');
 await page.getByRole('button',{name:'Close details'}).click();
 await page.getByRole('button',{name:'Save item'}).first().click();
 await page.getByRole('button',{name:'Saved',exact:true}).click();
 await expect(page.locator('.card')).toHaveCount(1);
});
test('mobile map and list',async({page})=>{
 await page.setViewportSize({width:375,height:812});
 await page.goto('http://127.0.0.1:5173/?campus=queens');
 await expect(page.getByRole('button',{name:'Map view'})).toBeVisible();
 await page.getByRole('button',{name:'Map view'}).click();
 await expect(page.getByRole('button',{name:'List view'})).toBeVisible();
 await page.getByRole('button',{name:'List view'}).click();
 await expect(page.getByLabel('Search food')).toBeVisible();
});

test('club registry is browsable and filterable',async({page})=>{
 await page.goto('http://127.0.0.1:5173/?campus=queens');
 await page.getByRole('button',{name:'Source coverage & freshness'}).click();
 await page.getByRole('button',{name:/Browse .* discovered accounts/}).click();
 await expect(page.getByRole('heading',{name:'Club account directory'})).toBeVisible();
 await page.getByLabel('Campus',{exact:true}).selectOption('ottawa');
 await page.getByLabel('Search accounts').fill('uocooking');
 await expect(page.getByRole('link',{name:'@uocooking'})).toBeVisible();
});
