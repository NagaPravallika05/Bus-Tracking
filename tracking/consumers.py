import json
from channels.generic.websocket import AsyncWebsocketConsumer


class TransitLiveConsumer(AsyncWebsocketConsumer):
    """Broadcasts live GPS location and seat occupancy updates for all buses."""

    async def connect(self):
        self.group_name = 'transit_live'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        if text_data:
            try:
                payload = json.loads(text_data)
            except json.JSONDecodeError:
                return
            if payload.get('type') == 'ping':
                await self.send(text_data=json.dumps({'type': 'pong'}))

    async def location_update(self, event):
        await self.send(text_data=json.dumps({
            'type': 'location_update',
            'data': event['data'],
        }))

    async def seat_update(self, event):
        await self.send(text_data=json.dumps({
            'type': 'seat_update',
            'data': event['data'],
        }))

    async def trip_update(self, event):
        await self.send(text_data=json.dumps({
            'type': 'trip_update',
            'data': event['data'],
        }))


class BusLiveConsumer(TransitLiveConsumer):
    """Scoped WebSocket stream for a single bus."""

    async def connect(self):
        bus_id = self.scope['url_route']['kwargs']['bus_id']
        self.group_name = f'bus_{bus_id}'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()


class RouteLiveConsumer(TransitLiveConsumer):
    """Scoped WebSocket stream for all buses assigned to a route."""

    async def connect(self):
        route_id = self.scope['url_route']['kwargs']['route_id']
        self.group_name = f'route_{route_id}'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
