from automigrate.adapters.npm_upgrade import NpmUpgrade


class VueUpgrade(NpmUpgrade):
    name = "vue"
    operation = "createApp"
    packages = {2: {"vue": "2.7.16"}, 3: {"vue": "3.5.22"}}
