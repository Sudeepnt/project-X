/**
 * Moving between pages. Hubs import these from here, never from the router library itself, so the day
 * the library changes only this file and the kit follow it.
 */
export { Link, useNavigate, useParams, useSearch } from "@tanstack/react-router";
