"""Run report: warnings and info lines, printed at the end."""


class Report:
    def __init__(self):
        self.warnings = []
        self.infos = []
        self.odds_api_remaining = None

    def warn(self, msg):
        self.warnings.append(msg)

    def info(self, msg):
        self.infos.append(msg)

    def lines(self):
        return ["WARNING: " + w for w in self.warnings] + ["info: " + i for i in self.infos]
