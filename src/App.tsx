import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type ForwardedRef,
  type PointerEvent as ReactPointerEvent,
} from "react";
import rawDataset from "./data/genres.json";
import type { Cluster, Genre, GenreDataset, MetricName } from "./types";

const dataset: GenreDataset = rawDataset;
const FILTERS = ["ALL", ...dataset.clusters.map((cluster) => cluster.name)];
const METRICS: MetricName[] = ["TEMPO", "DENSITY", "RAW", "WARMTH"];

interface Point {
  x: number;
  y: number;
}

interface MapHandle {
  flyTo: (id: string) => void;
  zoomBy: (factor: number) => void;
}

interface MapProps {
  genres: Genre[];
  clusters: Cluster[];
  selectedId: string;
  onSelect: (id: string) => void;
  onCursor: (point: Point) => void;
  onScale: (scale: number) => void;
}

function MapCanvas({ genres, clusters, selectedId, onSelect, onCursor, onScale }: MapProps, ref: ForwardedRef<MapHandle>) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const camera = useRef({ x: 0, y: 0, scale: 0.42 });
  const animation = useRef<{ start: number; from: Point; to: Point; fromScale: number; toScale: number } | null>(null);
  const hoverId = useRef("");
  const size = useRef({ width: 0, height: 0 });
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const [hoveredId, setHoveredId] = useState("");

  useImperativeHandle(ref, () => ({
    flyTo(id) {
      const target = genres.find((genre) => genre.id === id);
      if (!target) return;
      animation.current = {
        start: performance.now(),
        from: { x: camera.current.x, y: camera.current.y },
        to: { x: target.x, y: target.y },
        fromScale: camera.current.scale,
        toScale: Math.max(camera.current.scale, 0.82),
      };
    },
    zoomBy(factor) {
      camera.current.scale = Math.min(3.2, Math.max(0.18, camera.current.scale * factor));
      animation.current = null;
      onScale(camera.current.scale);
    },
  }), [genres, onScale]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const handleWheel = (event: WheelEvent) => {
      event.preventDefault();
      const bounds = canvas.getBoundingClientRect();
      const before = camera.current.scale;
      const after = Math.min(3.2, Math.max(0.18, before * Math.exp(-event.deltaY * 0.001)));
      const point = {
        x: camera.current.x + (event.clientX - bounds.left - bounds.width / 2) / before,
        y: camera.current.y + (event.clientY - bounds.top - bounds.height / 2) / before,
      };
      camera.current.x = point.x - (point.x - camera.current.x) * (before / after);
      camera.current.y = point.y - (point.y - camera.current.y) * (before / after);
      camera.current.scale = after;
      animation.current = null;
      onScale(after);
    };
    canvas.addEventListener("wheel", handleWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", handleWheel);
  }, [onScale]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const context = canvas.getContext("2d");
    if (!context) return;

    const resize = () => {
      const bounds = canvas.getBoundingClientRect();
      const ratio = window.devicePixelRatio || 1;
      size.current = { width: bounds.width, height: bounds.height };
      canvas.width = Math.max(1, Math.round(bounds.width * ratio));
      canvas.height = Math.max(1, Math.round(bounds.height * ratio));
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    resize();

    let frame = 0;
    const draw = (now: number) => {
      const { width, height } = size.current;
      const cam = camera.current;
      if (animation.current) {
        const transition = animation.current;
        const progress = Math.min(1, (now - transition.start) / 650);
        const eased = 1 - Math.pow(1 - progress, 3);
        cam.x = transition.from.x + (transition.to.x - transition.from.x) * eased;
        cam.y = transition.from.y + (transition.to.y - transition.from.y) * eased;
        cam.scale = transition.fromScale + (transition.toScale - transition.fromScale) * eased;
        if (progress === 1) {
          animation.current = null;
          onScale(cam.scale);
        }
      }

      context.fillStyle = "#000000";
      context.fillRect(0, 0, width, height);
      const screenX = (worldX: number) => width / 2 + (worldX - cam.x) * cam.scale;
      const screenY = (worldY: number) => height / 2 + (worldY - cam.y) * cam.scale;
      const step = [50, 100, 200, 500, 1000, 2000, 5000].find((candidate) => candidate * cam.scale >= 84) ?? 10000;

      context.lineWidth = 1;
      context.strokeStyle = "#262626";
      context.beginPath();
      const left = cam.x - width / (2 * cam.scale);
      const right = cam.x + width / (2 * cam.scale);
      const top = cam.y - height / (2 * cam.scale);
      const bottom = cam.y + height / (2 * cam.scale);
      for (let x = Math.floor(left / step) * step; x <= right; x += step) {
        const sx = Math.round(screenX(x)) + 0.5;
        context.moveTo(sx, 0);
        context.lineTo(sx, height);
      }
      for (let y = Math.floor(top / step) * step; y <= bottom; y += step) {
        const sy = Math.round(screenY(y)) + 0.5;
        context.moveTo(0, sy);
        context.lineTo(width, sy);
      }
      context.stroke();

      context.font = "9px 'IBM Plex Mono', monospace";
      context.fillStyle = "#737373";
      context.strokeStyle = "#737373";
      context.lineWidth = 1;
      for (let x = Math.floor(left / step) * step; x <= right; x += step) {
        const sx = Math.round(screenX(x)) + 0.5;
        context.beginPath();
        context.moveTo(sx, 0);
        context.lineTo(sx, 5);
        context.stroke();
        context.fillText(String(Math.round(x)), sx + 4, 15);
      }
      for (let y = Math.floor(top / step) * step; y <= bottom; y += step) {
        const sy = Math.round(screenY(y)) + 0.5;
        context.beginPath();
        context.moveTo(0, sy);
        context.lineTo(5, sy);
        context.stroke();
        context.fillText(String(Math.round(y)), 8, sy - 4);
      }

      const selected = genres.find((genre) => genre.id === selectedId);
      if (selected) {
        const parent = clusters.find((cluster) => cluster.name === selected.parent);
        const related = genres
          .filter((genre) => genre.parent === selected.parent && genre.id !== selected.id)
          .map((genre) => ({ genre, distance: Math.hypot(genre.x - selected.x, genre.y - selected.y) }))
          .sort((a, b) => a.distance - b.distance)
          .slice(0, 5);
        context.strokeStyle = "#737373";
        context.lineWidth = 1;
        context.beginPath();
        if (parent) {
          context.moveTo(screenX(selected.x), screenY(selected.y));
          context.lineTo(screenX(parent.x), screenY(parent.y));
        }
        for (const { genre } of related) {
          context.moveTo(screenX(selected.x), screenY(selected.y));
          context.lineTo(screenX(genre.x), screenY(genre.y));
        }
        context.stroke();
      }

      for (const cluster of clusters) {
        const x = screenX(cluster.x);
        const y = screenY(cluster.y);
        if (x < -180 || x > width + 180 || y < -70 || y > height + 70) continue;
        context.strokeStyle = "#737373";
        context.lineWidth = 1;
        context.strokeRect(Math.round(x) - 5.5, Math.round(y) - 5.5, 11, 11);
        context.fillStyle = "#737373";
        context.font = "10px 'IBM Plex Mono', monospace";
        context.fillText(cluster.name, x + 12, y + 3);
      }

      const labels: Array<{ left: number; right: number; top: number; bottom: number }> = [];
      if (cam.scale >= 0.24) {
        for (const genre of genres) {
          const x = screenX(genre.x);
          const y = screenY(genre.y);
          if (x < -10 || x > width + 10 || y < -10 || y > height + 10) continue;
          const selectedNode = genre.id === selectedId;
          const hoveredNode = genre.id === hoveredId;
          context.lineWidth = 1;
          if (selectedNode || hoveredNode) {
            context.fillStyle = "#ffffff";
            const nodeSize = selectedNode ? 7 : 6;
            context.fillRect(Math.round(x) - nodeSize / 2, Math.round(y) - nodeSize / 2, nodeSize, nodeSize);
          } else {
            context.strokeStyle = "#737373";
            context.strokeRect(Math.round(x) - 3, Math.round(y) - 3, 6, 6);
          }
          if (cam.scale >= 0.58 || selectedNode || hoveredNode) {
            const label = genre.name;
            context.font = selectedNode || hoveredNode
              ? "10px 'Inter', Arial, sans-serif"
              : "9px 'Inter', Arial, sans-serif";
            const labelWidth = context.measureText(label).width + 8;
            const labelLeft = x + 9;
            const box = { left: labelLeft, right: labelLeft + labelWidth, top: y - 10, bottom: y + 7 };
            if (selectedNode || hoveredNode || !labels.some((other) =>
              box.left < other.right && box.right > other.left && box.top < other.bottom && box.bottom > other.top
            )) {
              context.fillStyle = selectedNode || hoveredNode ? "#ffffff" : "#000000";
              context.fillRect(box.left, box.top, labelWidth, 17);
              context.fillStyle = selectedNode || hoveredNode ? "#000000" : "#ffffff";
              context.fillText(label, labelLeft + 4, y + 2);
              labels.push(box);
            }
          }
        }
      }

      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [clusters, genres, hoveredId, onScale, selectedId]);

  const worldPoint = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    return {
      x: camera.current.x + (event.clientX - bounds.left - bounds.width / 2) / camera.current.scale,
      y: camera.current.y + (event.clientY - bounds.top - bounds.height / 2) / camera.current.scale,
    };
  };

  const handlePointerDown = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    if (event.button !== 0) return;
    drag.current = { x: event.clientX, y: event.clientY, moved: false };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handlePointerMove = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const point = worldPoint(event);
    onCursor(point);
    if (camera.current.scale < 0.24) {
      if (hoverId.current) {
        hoverId.current = "";
        setHoveredId("");
      }
      return;
    }
    if (drag.current && event.buttons === 1) {
      const dx = event.clientX - drag.current.x;
      const dy = event.clientY - drag.current.y;
      if (Math.abs(dx) + Math.abs(dy) > 2) drag.current.moved = true;
      camera.current.x -= dx / camera.current.scale;
      camera.current.y -= dy / camera.current.scale;
      drag.current.x = event.clientX;
      drag.current.y = event.clientY;
      return;
    }
    let nearest = "";
    let nearestDistance = 13;
    for (const genre of genres) {
      const dx = bounds.width / 2 + (genre.x - camera.current.x) * camera.current.scale - (event.clientX - bounds.left);
      const dy = bounds.height / 2 + (genre.y - camera.current.y) * camera.current.scale - (event.clientY - bounds.top);
      const distance = Math.hypot(dx, dy);
      if (distance < nearestDistance) {
        nearestDistance = distance;
        nearest = genre.id;
      }
    }
    if (nearest !== hoverId.current) {
      hoverId.current = nearest;
      setHoveredId(nearest);
    }
  };

  const handlePointerUp = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    if (drag.current && !drag.current.moved && hoverId.current) onSelect(hoverId.current);
    drag.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  return (
    <canvas
      ref={canvasRef}
      className="map-canvas"
      aria-label="Interactive genre map. Drag to pan, scroll to zoom, and select a node to inspect it."
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={() => { drag.current = null; }}
      onPointerLeave={() => {
        if (!drag.current) {
          hoverId.current = "";
          setHoveredId("");
        }
      }}
    />
  );
}

const InteractiveMap = forwardRef(MapCanvas);

function App() {
  const mapRef = useRef<MapHandle>(null);
  const [activeFilter, setActiveFilter] = useState("ALL");
  const [selectedId, setSelectedId] = useState(dataset.genres[0]?.id ?? "");
  const [search, setSearch] = useState("");
  const [cursor, setCursor] = useState<Point>({ x: 0, y: 0 });
  const [zoom, setZoom] = useState(42);
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);
  const handleScale = useCallback((scale: number) => setZoom(Math.round(scale * 100)), []);

  useEffect(() => {
    if (selectedId) mapRef.current?.flyTo(selectedId);
  }, [selectedId]);

  const visibleGenres = useMemo(
    () => activeFilter === "ALL" ? dataset.genres : dataset.genres.filter((genre) => genre.parent === activeFilter),
    [activeFilter],
  );
  const visibleClusters = useMemo(
    () => activeFilter === "ALL" ? dataset.clusters : dataset.clusters.filter((cluster) => cluster.name === activeFilter),
    [activeFilter],
  );
  const selected = dataset.genres.find((genre) => genre.id === selectedId) ?? visibleGenres[0];
  const suggestions = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return [];
    return dataset.genres.filter((genre) =>
      genre.name.toLowerCase().includes(query) || genre.parent.toLowerCase().includes(query)
    ).slice(0, 6);
  }, [search]);
  const related = useMemo(() => selected
    ? dataset.genres
      .filter((genre) => genre.parent === selected.parent && genre.id !== selected.id)
      .map((genre) => ({ genre, distance: Math.hypot(genre.x - selected.x, genre.y - selected.y) }))
      .sort((a, b) => a.distance - b.distance)
      .slice(0, 8)
      .map(({ genre }) => genre)
    : [], [selected]);

  const selectGenre = useCallback((genre: Genre, keepFilter = false) => {
    setSelectedId(genre.id);
    if (!keepFilter) setActiveFilter("ALL");
    setSearch("");
    setSuggestionsOpen(false);
  }, []);

  const handleSearch = (event: ChangeEvent<HTMLInputElement>) => {
    setSearch(event.target.value);
    setSuggestionsOpen(true);
  };

  const randomGenre = () => {
    const candidates = visibleGenres;
    if (!candidates.length) return;
    const next = candidates[Math.floor(Math.random() * candidates.length)];
    selectGenre(next, true);
  };

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand-block">
          <div className="brand-mark" aria-hidden="true">GI</div>
          <div>
            <div className="eyebrow">MUSIC / CLASSIFICATION SYSTEM</div>
            <h1>GENRE INDEX</h1>
          </div>
        </div>
        <div className="search-wrap">
          <label htmlFor="genre-search" className="sr-only">Search genres</label>
          <span className="search-icon" aria-hidden="true">⌕</span>
          <input
            id="genre-search"
            type="search"
            placeholder="SEARCH INDEX"
            value={search}
            autoComplete="off"
            onChange={handleSearch}
            onFocus={() => setSuggestionsOpen(true)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && suggestions[0]) selectGenre(suggestions[0]);
              if (event.key === "Escape") setSuggestionsOpen(false);
            }}
          />
          {suggestionsOpen && suggestions.length > 0 && (
            <div className="suggestions" role="listbox">
              {suggestions.map((genre) => (
                <button key={genre.id} role="option" aria-selected={genre.id === selectedId} onClick={() => selectGenre(genre)}>
                  <span>{genre.name}</span><small>{genre.parent}</small>
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="node-count">
          <span className="eyebrow">NODES</span>
          <strong>{dataset.genres.length.toLocaleString("en-US")}</strong>
        </div>
      </header>

      <nav className="filterbar" aria-label="Macro-genre filters">
        <span className="filter-label">SECTOR</span>
        {FILTERS.map((filter) => (
          <button
            key={filter}
            className={`filter-button ${activeFilter === filter ? "active" : ""}`}
            onClick={() => {
              setActiveFilter(filter);
              const first = filter === "ALL"
                ? dataset.genres[0]
                : dataset.genres.find((genre) => genre.parent === filter);
              setSelectedId(first?.id ?? "");
            }}
            aria-pressed={activeFilter === filter}
          >
            {filter}
          </button>
        ))}
        <span className="filter-result">{visibleGenres.length} SHOWN</span>
      </nav>

      <section className="workspace">
        <div className="map-stage">
          <div className="map-meta">
            <span>SPATIAL DISTRIBUTION</span>
            <span>WIKIPEDIA / EN</span>
          </div>
          <InteractiveMap
            ref={mapRef}
            genres={visibleGenres}
            clusters={visibleClusters}
            selectedId={selected?.id ?? ""}
            onSelect={(id) => {
              const genre = dataset.genres.find((item) => item.id === id);
              if (genre) selectGenre(genre, true);
            }}
            onCursor={setCursor}
            onScale={handleScale}
          />
          <div className="map-corner map-corner-tl">FIG 01 / GENRE TOPOGRAPHY</div>
          <div className="map-corner map-corner-br">X / Y UNITS · DETERMINISTIC PROJECTION</div>
        </div>

        <aside className="inspector" aria-label="Selected genre details">
          {selected ? (
            <>
              <div className="inspector-head">
                <div className="eyebrow">INDEX / {String(dataset.genres.findIndex((genre) => genre.id === selected.id) + 1).padStart(3, "0")}</div>
                <h2>{selected.name}</h2>
                <div className="parent-line"><span>PARENT</span><strong>{selected.parent}</strong></div>
                <div className="coordinate-line">
                  <span>COORD</span><strong>({selected.x.toFixed(1)}, {selected.y.toFixed(1)})</strong>
                </div>
              </div>
              <div className="inspector-section summary-section">
                <div className="section-title">DESCRIPTION <a href={selected.source} target="_blank" rel="noreferrer">WIKIPEDIA ↗</a></div>
                <p>{selected.summary}</p>
                <div className="tag-row">
                  {selected.tags.map((tag, index) => (
                    <span key={`${tag}-${index}`}>
                      {index > 0 && <span className="tag-separator"> / </span>}{tag}
                    </span>
                  ))}
                </div>
              </div>
              <div className="inspector-section metric-section">
                <div className="section-title">AUDIO PROFILE <span>EST. / 0–100</span></div>
                {METRICS.map((metric) => (
                  <div className="metric-row" key={metric}>
                    <span>{metric}</span>
                    <div className="meter" aria-label={`${metric} ${selected.metrics[metric]} out of 100`}>
                      <span style={{ width: `${selected.metrics[metric]}%` }} />
                    </div>
                    <strong>{String(selected.metrics[metric]).padStart(2, "0")}</strong>
                  </div>
                ))}
              </div>
              <div className="inspector-section related-section">
                <div className="section-title">RELATED SUBGENRES <span>{related.length.toString().padStart(2, "0")}</span></div>
                <div className="related-list">
                  {related.map((genre) => (
                    <button key={genre.id} onClick={() => selectGenre(genre, true)}>
                      <span>{genre.name}</span><span className="arrow">↗</span>
                    </button>
                  ))}
                </div>
              </div>
              <div className="inspector-section artists-section">
                <div className="section-title">NOTABLE ARTISTS <span>{selected.artists.length.toString().padStart(2, "0")}</span></div>
                <ol className="artist-list">
                  {selected.artists.map((artist, index) => (
                    <li key={artist}>
                      <span className="artist-number">{String(index + 1).padStart(2, "0")}</span>
                          <span className="artist-name">{artist}</span>
                          <a href={selected.artistSources[index]} target="_blank" rel="noreferrer" aria-label={`Open ${artist} on Wikipedia`}>WIKI ↗</a>
                          <a href={`https://www.youtube.com/results?search_query=${encodeURIComponent(artist)}`} target="_blank" rel="noreferrer" aria-label={`Search for ${artist} on YouTube`}>PLAY ↗</a>
                    </li>
                  ))}
                </ol>
              </div>
              <div className="inspector-foot">
                <span>DATA / WIKIPEDIA API</span>
                <a href={selected.source} target="_blank" rel="noreferrer">SOURCE ARTICLE ↗</a>
              </div>
            </>
          ) : (
            <div className="empty-inspector">NO GENRE RECORDS IN THIS VIEW</div>
          )}
        </aside>
      </section>

      <footer className="statusbar">
        <div className="cursor-position"><span className="status-led" />CURSOR <strong>({Math.round(cursor.x)}, {Math.round(cursor.y)})</strong></div>
        <div className="zoom-controls">
          <button aria-label="Zoom out" onClick={() => mapRef.current?.zoomBy(1 / 1.2)}>[ − ]</button>
          <span>{zoom}%</span>
          <button aria-label="Zoom in" onClick={() => mapRef.current?.zoomBy(1.2)}>[ + ]</button>
        </div>
        <div className="status-right">
          <span>{dataset.sourceLists.length} SOURCE LISTS</span>
          <button className="random-button" onClick={randomGenre} disabled={!visibleGenres.length}>RANDOM GENRE</button>
        </div>
      </footer>
    </main>
  );
}

export default App;
