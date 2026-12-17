import { definePlugin } from "@decky/api";
import { DropdownItem, PanelSection, PanelSectionRow, Field, Router, staticClasses } from "@decky/ui";
import { useEffect, useState } from "react";
import { FaBolt } from "react-icons/fa";
import { GamePanel } from "./GamePanel";
import * as api from "./api";

function Content() {
  const running = Router.MainRunningApp;
  const runningId = running ? Number(running.appid) : 0;
  const [games, setGames] = useState<api.GameEntry[]>([]);
  const [selected, setSelected] = useState<number>(runningId);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void api.listInstalledGames().then((r) => {
      if (r.ok) {
        setGames(r.result.games);
        if (!selected && r.result.games.length) setSelected(r.result.games[0].appid);
      } else setError(r.error);
    });
  }, []);

  const options = games.map((g) => ({
    data: g.appid,
    label: `${g.appid === runningId ? "▶ " : ""}${g.warpdeck_installed ? "● " : ""}${g.name}`,
  }));

  return (
    <>
      <PanelSection title="WarpDeck">
        {running && (
          <PanelSectionRow>
            <Field label="Running" description={`${running.display_name} (${running.appid})`} />
          </PanelSectionRow>
        )}
        {error && <PanelSectionRow><Field label="Error" description={error} /></PanelSectionRow>}
        {!error && games.length === 0 && (
          <PanelSectionRow>
            <Field description="No Steam games found. Check the Steam library path in the plugin settings." />
          </PanelSectionRow>
        )}
        {games.length > 0 && (
          <PanelSectionRow>
            <DropdownItem label="Game" rgOptions={options} selectedOption={selected}
              onChange={(o) => setSelected(o.data as number)} />
          </PanelSectionRow>
        )}
      </PanelSection>
      {selected > 0 && <GamePanel key={selected} appid={selected} />}
    </>
  );
}

export default definePlugin(() => ({
  name: "WarpDeck",
  titleView: <div className={staticClasses.Title}>WarpDeck</div>,
  content: <Content />,
  icon: <FaBolt />,
  onDismount() {},
}));
