import { MapboxOverlay } from "@deck.gl/mapbox";
import { useCallback, useEffect, useRef } from "react";
import { Map, useControl, type MapRef, type ViewState } from "react-map-gl/maplibre";
import { setWorkerUrl } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
// MapLibre looks for its worker next to its own file, which a bundler moves. Let Vite build it.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import type { Roads } from "../lib/api";
import { clock } from "../lib/clock";
import { positionAt, type RunIndex } from "../lib/timeline";
import { frameLayers, type Selection } from "./layers";
import { HOME_VIEW, MAP_STYLE } from "./style";

setWorkerUrl(workerUrl);

type Props = {
  index: RunIndex | null;
  roads: Roads | null;
  speedScale: number;
  hexagons?: boolean;
  selection?: Selection;
  onSelect?: (s: Selection) => void;
  follow?: boolean;
  onUnfollow?: () => void;
  /** Pass both to keep several maps looking at the same place. */
  view?: Partial<ViewState>;
  onView?: (v: ViewState) => void;
};

function DeckOverlay({ onReady }: { onReady: (o: MapboxOverlay) => void }) {
  const overlay = useControl(() => new MapboxOverlay({ interleaved: false, layers: [] }));
  useEffect(() => onReady(overlay), [overlay, onReady]);
  return null;
}

export function CityMap(props: Props) {
  const mapRef = useRef<MapRef>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  // the draw loop reads the latest props without re-subscribing to the clock
  const latest = useRef(props);
  latest.current = props;

  const draw = useCallback(() => {
    const overlay = overlayRef.current;
    if (!overlay) return;
    const { index, roads, speedScale, hexagons, selection, follow, onSelect } = latest.current;
    overlay.setProps({
      layers: frameLayers(index, roads, {
        t: clock.t,
        speed: clock.speed,
        playing: clock.playing,
        selection: selection ?? null,
        hexagons: !!hexagons,
        speedScale,
      }),
      getCursor: ({ isDragging, isHovering }) => (isDragging ? "grabbing" : isHovering && onSelect ? "pointer" : "grab"),
      onClick: (info) => {
        if (!onSelect) return;
        const id = (info.object as { id?: number; order?: { id: number } } | undefined);
        if (info.layer?.id === "riders" && id?.id != null) onSelect({ kind: "rider", id: id.id });
        else if (info.layer?.id === "orders" && id?.order) onSelect({ kind: "order", id: id.order.id });
        else onSelect(null);
      },
      pickingRadius: 6,
    });
    if (follow && selection?.kind === "rider" && index) {
      const trip = index.trips.get(selection.id);
      if (trip) mapRef.current?.jumpTo({ center: positionAt(trip.path, clock.t) });
    }
  }, []);

  const onReady = useCallback(
    (overlay: MapboxOverlay) => {
      overlayRef.current = overlay;
      draw();
    },
    [draw],
  );

  useEffect(() => clock.subscribe(draw), [draw]);
  useEffect(draw); // props changed

  return (
    <Map
      ref={mapRef}
      mapStyle={MAP_STYLE}
      {...(props.view ? { ...props.view } : { initialViewState: HOME_VIEW })}
      onMove={(e) => props.onView?.(e.viewState)}
      onDragStart={() => props.onUnfollow?.()}
      dragRotate={false}
      pitchWithRotate={false}
      attributionControl={{ compact: false }}
      // Without tiles (offline) the roads and riders still draw; say so quietly instead of erroring.
      onError={(e) => console.warn("basemap:", e.error?.message)}
      style={{ width: "100%", height: "100%" }}
    >
      <DeckOverlay onReady={onReady} />
    </Map>
  );
}
