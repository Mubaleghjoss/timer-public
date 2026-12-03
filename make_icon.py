from PIL import Image, ImageDraw

size = 256
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.ellipse((18, 18, 238, 238), fill=(41, 45, 59, 255), outline=(175, 197, 255, 255), width=10)
d.ellipse((38, 38, 218, 218), outline=(99, 140, 235, 255), width=5)
d.line((128, 128, 128, 67), fill=(242, 245, 255, 255), width=12)
d.line((128, 128, 178, 157), fill=(242, 245, 255, 255), width=12)
d.ellipse((116, 116, 140, 140), fill=(175, 197, 255, 255))
for x, y in ((128, 28), (228, 128), (128, 228), (28, 128)):
    d.ellipse((x-5, y-5, x+5, y+5), fill=(242, 245, 255, 255))
img.save("timer.ico", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
print("timer.ico created")
