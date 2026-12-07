"""Navigation helper for in-app views, without reloading tab-local work."""
def go(page, expect, name):
    page.locator(f'[data-nav="{name}"]').click()
    expect(page.locator(f'[data-nav="{name}"]')).to_have_attribute("aria-current","page")
    expect(page.locator(f'[data-page="{name}"]')).to_be_visible()
    expect(page.locator("[data-page]:visible")).to_have_count(1)
