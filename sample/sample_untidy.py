def greet(name): return f"Hello, {name}!"
class Greeter: 
 def __init__(self,prefix="Hi"): self.prefix=prefix
 def say(self,who): print(f"{self.prefix}, {who}!")
if __name__=="__main__":
 g=Greeter(); g.say("World")
 for i in range(3): print(greet("User"))
