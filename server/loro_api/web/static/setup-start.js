/* Settings page: Starts the page: runs after every other setup-*.js has loaded. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    init().catch((err) => banner(LoroI18n.t(`Could not load the settings: ${err.message}`), false));
