"""Exercise real HA actions against local providers."""

from homeassistant.core import Context, CoreState


async def test_offline_providers(hass):
    assert hass.state is CoreState.running
    users = [
        user
        for user in await hass.auth.async_get_users()
        if not user.is_admin and not user.system_generated
    ]
    assert len(users) == 2
    for user in users:
        context = Context(user_id=user.id)
        response = await hass.services.async_call(
            "todo",
            "get_items",
            {"entity_id": "todo.practice", "status": ["needs_action", "completed"]},
            blocking=True,
            return_response=True,
            context=context,
        )
        items = response["todo.practice"]["items"]
        assert [(row["summary"], row["status"]) for row in items] == [
            ("Tea", "needs_action"),
            ("Rice", "completed"),
        ]
        result = await hass.services.async_call(
            "ai_task",
            "generate_data",
            {
                "entity_id": "ai_task.practice_vision",
                "task_name": "practice",
                "instructions": "Return an empty list.",
            },
            blocking=True,
            return_response=True,
            context=context,
        )
        assert result["data"] == {"lines": []}
