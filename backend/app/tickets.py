"""Support tickets: anybody in the company and every dealer may raise one. All of them arrive in Sales, under Support tickets."""
from .core import notify


def raised(ctx, x):
    """Says who asked, and tells the people who answer."""
    dealer = bool(ctx.profile.customer_id)
    x.data = {**x.data, "raised": f"{ctx.user.name} ({'dealer' if dealer else ctx.role.name})"[:200], "dealer": dealer}
    if ctx.can("crm.edit"):
        others = [x.user_id] if x.user_id and x.user_id != ctx.uid else []
        return notify(ctx, f"Support ticket {x.no} is yours", x.title, f"/app/doc/ticket/{x.id}", "info", users=others) if others else None
    if x.user_id == ctx.uid:  # whoever asks does not also answer
        x.user_id = None
    notify(ctx, f"New support ticket {x.no}", f"{x.data['raised']}: {x.title}"[:300], f"/app/doc/ticket/{x.id}", "warn" if x.data.get("priority") == "high" else "info", users=[x.user_id] if x.user_id else [], perm="sales.dashboard")


def answered(ctx, x, given):
    if x.created_by and x.created_by != ctx.uid:
        notify(ctx, f"Answer to {x.no}: {x.title}"[:200], given["answer"][:300], "/dealer/tickets" if x.data.get("dealer") else f"/app/doc/ticket/{x.id}", "good", users=[x.created_by])
