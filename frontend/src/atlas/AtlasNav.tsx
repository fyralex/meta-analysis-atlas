import { NavLink, useLocation } from "react-router";

/** The Atlas's row of links: the map itself, and how it changed (#192, placement approved on the issue). */
export function AtlasNav() {
  // the map's choices live in the address; they go along both ways, so a visit to the history keeps them
  const { search } = useLocation();
  return (
    <nav aria-label="Atlas" className="subnav">
      <NavLink to={`/atlas${search}`} end>
        The map
      </NavLink>
      <NavLink to={`/atlas/history${search}`}>How the map changed</NavLink>
    </nav>
  );
}
