// The space switcher: All, then each space, the one chosen on this device pressed (shell/space.ts).

import { useQuery } from "@tanstack/react-query";

import { Segmented } from "@/components/segmented";
import { spacesQuery } from "@/shell/queries";
import { ALL_SPACES, chooseSpace, useSpace } from "@/shell/space";

export function SpaceSwitcher() {
  const space = useSpace();
  const { data: spaces = [] } = useQuery(spacesQuery);
  if (!spaces.length) return null;
  const segments = [
    { id: ALL_SPACES, label: "All" },
    ...spaces.map((s) => ({ id: s.id, label: s.name })),
  ];
  return (
    <Segmented
      label="Space"
      segments={segments}
      value={space ?? ALL_SPACES}
      onChange={chooseSpace}
    />
  );
}
