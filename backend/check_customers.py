import asyncio
from golfler_client import golfler_from_env

async def check():
    golfler = golfler_from_env()
    print(f'course_id={golfler.course_id}, web_api_base={golfler.web_api_base}')

    for term in ['chris', 'tucker', 'chris@golfler.com']:
        customers = await golfler.search_customer(term)
        if customers:
            for c in customers:
                print(f"Found: {c['first_name']} {c['last_name']} | {c['email']} | ID={c['customer_id']}")
        else:
            print(f"No results for '{term}'")

    await golfler.close()

asyncio.run(check())
