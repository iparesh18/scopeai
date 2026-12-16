# Re-export every table model so `import app.models` registers them all (like models/index.js).
from app.models.brief import Brief  # noqa: F401
from app.models.scope_version import ScopeVersion  # noqa: F401
