"""Correlation over retained, minimized audit records."""

def linked_events(events, operation_id=None, delivery_id=None):
    if operation_id is not None:
        deliveries = {event["delivery_id"] for event in events
                      if event.get("operation_id") == operation_id and "delivery_id" in event}
        return [event for event in events if event.get("operation_id") == operation_id
                or ("operation_id" not in event and event.get("delivery_id") in deliveries)]
    if delivery_id is not None:
        operations = {event["operation_id"] for event in events
                      if event.get("delivery_id") == delivery_id and "operation_id" in event}
        return [event for event in events if event.get("delivery_id") == delivery_id or event.get("operation_id") in operations]
    return list(events)
