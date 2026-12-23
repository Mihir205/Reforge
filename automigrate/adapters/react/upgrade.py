from automigrate.adapters.npm_upgrade import NpmUpgrade


class ReactUpgrade(NpmUpgrade):
    name = "react"
    operation = "createRoot"
    packages = {
        18: {"react": "18.3.1", "react-dom": "18.3.1"},
        19: {"react": "19.2.4", "react-dom": "19.2.4"},
    }
