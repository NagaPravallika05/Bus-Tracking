"""Clearly labelled Development Simulation Mode worker for moving buses along routes."""
import time
from django.core.management.base import BaseCommand
from buses.models import Bus
from tracking.models import BusLocation
from tracking.services import record_bus_location
from trips.models import Trip


class Command(BaseCommand):
    help = (
        'DEVELOPMENT SIMULATION MODE ONLY: moves active buses along their assigned route stops '
        'and broadcasts simulated coordinates marked with is_simulated=True.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--interval', type=float, default=3.0, help='Seconds between updates')
        parser.add_argument('--steps', type=int, default=0, help='Number of updates (0 = infinite)')

    def handle(self, *args, **options):
        interval = max(1.0, options['interval'])
        max_steps = options['steps']
        buses = list(Bus.objects.filter(is_active=True, assigned_route__isnull=False).select_related('assigned_route'))
        if not buses:
            self.stdout.write(self.style.WARNING('No active buses with routes found.'))
            return

        paths = {}
        progress = {}
        for idx, bus in enumerate(buses):
            stops = list(bus.assigned_route.ordered_stops())
            if len(stops) >= 2:
                paths[bus.id] = [(float(rs.stop.latitude), float(rs.stop.longitude)) for rs in stops]
                progress[bus.id] = (idx * 0.25) % 1.0

        self.stdout.write(self.style.WARNING(
            f'[SIMULATION MODE] Moving {len(paths)} buses every {interval}s. '
            'All pings are tagged is_simulated=True.'
        ))
        step = 0
        try:
            while max_steps == 0 or step < max_steps:
                for bus in buses:
                    if bus.id not in paths:
                        continue
                    pts = paths[bus.id]
                    t = progress[bus.id]
                    seg_count = len(pts) - 1
                    scaled = t * seg_count
                    seg_idx = min(int(scaled), seg_count - 1)
                    frac = scaled - seg_idx
                    lat1, lng1 = pts[seg_idx]
                    lat2, lng2 = pts[seg_idx + 1]
                    lat = lat1 + (lat2 - lat1) * frac
                    lng = lng1 + (lng2 - lng1) * frac
                    trip = Trip.objects.filter(bus=bus, status__in=[Trip.Status.ACTIVE, Trip.Status.DELAYED]).first()
                    record_bus_location(
                        bus,
                        latitude=lat,
                        longitude=lng,
                        speed_kmh=21.0,
                        trip=trip,
                        source=BusLocation.Source.SIMULATION,
                        is_simulated=True,
                    )
                    progress[bus.id] = (t + 0.04) % 1.0
                step += 1
                if max_steps == 0 or step < max_steps:
                    time.sleep(interval)
        except KeyboardInterrupt:
            self.stdout.write('\nSimulation stopped.')
