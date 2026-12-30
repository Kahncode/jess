// Where Jess goes out from, in Tools and models (setup-notices.js): the server, or a computer at home while it is on.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { Line } from "@/components/surfaces";
import { homeRouteQuery, isOnText, lastUsedText } from "@/routes/settings/home-route-data";
import { useFormat } from "@/shell/format";

export function WhereOut() {
  const format = useFormat();
  const { data: route } = useQuery(homeRouteQuery);
  if (!route) return null;
  const computer = route.turned_on ? route.computer : null;
  return (
    <Line
      main="Where I go out from"
      note={
        computer
          ? `${computer.name} when it is on, or else the server. ${isOnText(route)}. ${lastUsedText(route, format)}`
          : "The server"
      }
      end={
        <Link
          className="link"
          to="/settings/$page"
          params={{ page: "home-route" }}
          aria-label="Change: Where I go out from"
        >
          Change
        </Link>
      }
    />
  );
}
