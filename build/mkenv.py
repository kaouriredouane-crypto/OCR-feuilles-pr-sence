import asyncio
import os

import rattler
from rattler import Platform


async def main():
    recs = await rattler.solve(["conda-forge"], ["python 3.12.*", "tk", "pip"],
                               platforms=[Platform("win-64"), Platform("noarch")],
                               virtual_packages=[])
    for r in recs:
        print(r.name.normalized, r.version)
    await rattler.install(recs, target_prefix=os.path.join(os.path.dirname(os.path.abspath(__file__)), "winpy"),
                          platform=Platform("win-64"), execute_link_scripts=False)
asyncio.run(main())
