/* NihonJung PWA — app shell */
const { useState: useStateApp } = React;

function App() {
  const [tab, setTab] = useStateApp("you");
  const [lang, setLang] = useStateApp("EN");
  const [theme, setTheme] = useStateApp("dark");

  React.useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  const controls = (
    <div style={{ display: "flex", gap: 7, alignItems: "center" }}>
      <ThemeToggle theme={theme} onToggle={() => setTheme(theme === "dark" ? "light" : "dark")} />
      <LangToggle lang={lang} onToggle={() => setLang(lang === "EN" ? "ID" : "EN")} />
    </div>
  );

  let screen;
  if (tab === "speak") screen = <SpeakScreen controls={controls} />;
  else if (tab === "translate") screen = <TranslateScreen controls={controls} />;
  else if (tab === "kanji") screen = <KanjiScreen controls={controls} />;
  else if (tab === "learn") screen = <LearnScreen lang={lang} controls={controls} />;
  else screen = <DashboardScreen onStart={setTab} controls={controls} />;

  return (
    <div className="device">
      <StatusBar />
      {screen}
      <TabBar active={tab} onChange={setTab} />
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
