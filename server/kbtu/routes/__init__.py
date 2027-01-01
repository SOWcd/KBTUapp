"""The API's routes, one module per area. Each module's `add(api, s)` adds its routes to the app's own APIRouter
(app.router: FastAPI's include_router would nest them a level deeper), in AREAS' order. A request goes to the first
route that matches it, so where two areas' paths can match one URL (`/api/{kind}s/{tid}/comments` and
`/api/chess/games/{gid}`), the earlier area wins; the pages' catch-all comes last."""
from . import (admin, ako, bday, campus, casting, mc_smp, certs, chats, clubs, events, fchannel, forum, friends, gpaquest, help, live, me, oidc, pages,
               posts, registry, screens, signin, spring, studio, uploads)
from .shared import Setup

AREAS = (signin, me, admin, screens, events, studio, clubs, bday, chats, posts, friends, casting, uploads, registry, forum,
         fchannel, ako, gpaquest, help, campus, certs, mc_smp, live, spring, oidc, pages)

__all__ = ["AREAS", "Setup"]
